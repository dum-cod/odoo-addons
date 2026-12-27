from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import UserError

DOC_TYPES = [
    ("writeoff", "Write-off"),
    ("posting", "Posting"),
    ("regrading", "Regrading"),
]
VIRTUAL_LOCATION = {
    "writeoff": "fashion_consignment.location_writeoff",
    "posting": "fashion_consignment.location_posting",
    "regrading": "fashion_consignment.location_regrading",
}
ACCOUNT_DOMAIN = [("account_type", "not in", (
    "asset_receivable", "liability_payable", "asset_cash", "liability_credit_card"))]


class FcStockDocument(models.Model):
    """Stock document: write-off, posting (surplus) and regrading.
    Validate moves the stock and posts the journal entry in one step."""
    _name = "fc.stock.document"
    _description = "Stock Document"
    _inherit = ["mail.thread"]
    _order = "date desc, id desc"

    name = fields.Char(default="New", readonly=True, copy=False)
    doc_type = fields.Selection(DOC_TYPES, string="Type", required=True, readonly=True)
    state = fields.Selection([("draft", "Draft"), ("done", "Done")], default="draft",
                             readonly=True, copy=False, tracking=True)
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True,
                       help="Date of the stock moves and of the journal entry.")
    company_id = fields.Many2one("res.company", required=True, readonly=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    location_id = fields.Many2one(
        "stock.location", string="Location", required=True, tracking=True,
        domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    account_id = fields.Many2one(
        "account.account", string="Account", tracking=True, domain=ACCOUNT_DOMAIN,
        help="Write-off: expense account. Posting: account credited for the surplus.")
    note = fields.Text()
    line_ids = fields.One2many("fc.stock.document.line", "document_id", string="Lines", copy=True)
    move_ids = fields.One2many("stock.move", "fc_document_id", string="Stock Moves", readonly=True)
    account_move_ids = fields.Many2many("account.move", compute="_compute_account_move_ids",
                                        string="Journal Entries")
    amount_total = fields.Monetary(compute="_compute_amount_total", currency_field="currency_id")

    # ------------------------------------------------------------------ defaults / compute
    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        doc_type = res.get("doc_type") or self.env.context.get("default_doc_type")
        if doc_type:
            last = self.search([("doc_type", "=", doc_type), ("company_id", "=", self.env.company.id)],
                               order="id desc", limit=1)
            if last:
                if "location_id" in fields_list and not res.get("location_id"):
                    res["location_id"] = last.location_id.id
                if doc_type != "regrading" and "account_id" in fields_list and not res.get("account_id"):
                    res["account_id"] = last.account_id.id
        return res

    @api.depends("move_ids.account_move_id")
    def _compute_account_move_ids(self):
        for doc in self:
            doc.account_move_ids = doc.move_ids.account_move_id

    @api.depends("line_ids.amount")
    def _compute_amount_total(self):
        for doc in self:
            doc.amount_total = sum(doc.line_ids.mapped("amount"))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            doc_type = vals.get("doc_type") or self.env.context.get("default_doc_type")
            if vals.get("name", "New") == "New" and doc_type:
                vals["name"] = self.env["ir.sequence"].next_by_code("fc.stock.document." + doc_type) or "New"
        return super().create(vals_list)

    def unlink(self):
        if any(doc.state == "done" for doc in self):
            raise UserError(self.env._("A validated document cannot be deleted. "
                                       "Create an opposite document instead."))
        return super().unlink()

    # ------------------------------------------------------------------ actions
    def action_validate(self):
        for doc in self:
            doc._fc_check()
            doc._fc_validate()
            doc.state = "done"
        return True

    def action_view_journal_entries(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Journal Entries"),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("id", "in", self.account_move_ids.ids)],
        }

    def action_view_stock_moves(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Stock Moves"),
            "res_model": "stock.move",
            "view_mode": "list,form",
            "domain": [("fc_document_id", "=", self.id)],
        }

    # ------------------------------------------------------------------ checks
    def _fc_check(self):
        self.ensure_one()
        _ = self.env._
        if self.state != "draft":
            raise UserError(_("Document %s is already validated.", self.name))
        if not self.line_ids:
            raise UserError(_("Add at least one line."))
        if self.date > fields.Date.context_today(self):
            raise UserError(_("The document date cannot be in the future."))
        if self.doc_type in ("writeoff", "posting") and not self.account_id:
            raise UserError(_("Set the account."))
        if not self.company_id.account_stock_journal_id:
            raise UserError(_("Set the Inventory Valuation journal: Accounting > Configuration > "
                              "Settings > Inventory Valuation."))
        needed = defaultdict(float)
        for line in self.line_ids:
            products = line.product_id | (line.product_to_id if self.doc_type == "regrading" else line.product_id)
            if line.product_id.uom_id.compare(line.quantity, 0) <= 0:
                raise UserError(_("Quantity must be positive: %s", line.product_id.display_name))
            if self.doc_type == "regrading":
                if not line.product_to_id:
                    raise UserError(_("Set the product to post for %s.", line.product_id.display_name))
                if line.product_to_id == line.product_id:
                    raise UserError(_("Regrading needs two different products: %s", line.product_id.display_name))
                if line.product_to_id.uom_id != line.product_id.uom_id:
                    raise UserError(_("Both products of a regrading line must have the same unit: %(a)s / %(b)s",
                                      a=line.product_id.display_name, b=line.product_to_id.display_name))
            if self.doc_type == "posting" and self.currency_id.compare_amounts(line.amount, 0) < 0:
                raise UserError(_("Amount cannot be negative: %s", line.product_id.display_name))
            for product in products:
                product = product.with_company(self.company_id)
                if not product.is_storable:
                    raise UserError(_("%s is not a stock-tracked product.", product.display_name))
                if product.tracking != "none":
                    raise UserError(_("Products with lots or serial numbers are not supported: %s",
                                      product.display_name))
                if product.valuation != "real_time":
                    raise UserError(_("The category of %s must use Perpetual valuation.", product.display_name))
                if not product._get_product_accounts()["stock_valuation"]:
                    raise UserError(_("The category of %s has no Stock Valuation Account.", product.display_name))
            if self.doc_type in ("writeoff", "regrading"):
                needed[line.product_id] += line.quantity
        for product, qty in needed.items():
            available = product.with_company(self.company_id).with_context(location=self.location_id.id).qty_available
            if product.uom_id.compare(qty, available) > 0:
                raise UserError(_("Not enough %(product)s in %(location)s: needed %(qty)s, available %(available)s.",
                                  product=product.display_name, location=self.location_id.display_name,
                                  qty=qty, available=available))

    # ------------------------------------------------------------------ validation
    def _fc_virtual_location(self):
        location = self.env.ref(VIRTUAL_LOCATION[self.doc_type], raise_if_not_found=False)
        if not location:
            raise UserError(self.env._("Technical location for %s is missing. Upgrade the module.", self.doc_type))
        return location

    def _fc_move_vals(self, line, product, src, dst):
        return {
            "product_id": product.id,
            "product_uom": product.uom_id.id,
            "product_uom_qty": line.quantity,
            "company_id": self.company_id.id,
            "state": "confirmed",
            "location_id": src.id,
            "location_dest_id": dst.id,
            "picked": True,
            "fc_document_id": self.id,
            "fc_line_id": line.id,
            "move_line_ids": [(0, 0, {
                "product_id": product.id,
                "product_uom_id": product.uom_id.id,
                "quantity": line.quantity,
                "location_id": src.id,
                "location_dest_id": dst.id,
                "company_id": self.company_id.id,
            })],
        }

    def _fc_validate(self):
        self.ensure_one()
        virtual = self._fc_virtual_location()
        Move = self.env["stock.move"].with_company(self.company_id).with_context(force_period_date=self.date)
        ProductValue = self.env["product.value"].sudo()
        cur = self.currency_id
        lines = self.line_ids

        if self.doc_type == "writeoff":
            moves = Move.create([self._fc_move_vals(l, l.product_id, self.location_id, virtual) for l in lines])
            moves._action_done()
            for line, move in zip(lines, moves):
                line.move_id = move
            all_moves = moves

        elif self.doc_type == "posting":
            moves = Move.create([self._fc_move_vals(l, l.product_id, virtual, self.location_id) for l in lines])
            for line, move in zip(lines, moves):
                line.move_id = move
                ProductValue.create({
                    "move_id": move.id,
                    "value": line.amount,
                    "company_id": self.company_id.id,
                    "description": self.name,
                })
            moves._action_done()
            all_moves = moves

        else:  # regrading: first take out, then post in at exactly the taken-out value
            outs = Move.create([self._fc_move_vals(l, l.product_id, self.location_id, virtual) for l in lines])
            outs._action_done()
            for line, move in zip(lines, outs):
                line.move_id = move
            ins = Move.create([self._fc_move_vals(l, l.product_to_id, virtual, self.location_id) for l in lines])
            for line, move in zip(lines, ins):
                line.move_to_id = move
                ProductValue.create({
                    "move_id": move.id,
                    "value": line.move_id.value,
                    "company_id": self.company_id.id,
                    "description": self.name,
                })
            ins._action_done()
            all_moves = outs | ins

        not_done = all_moves.filtered(lambda m: m.state != "done")
        if not_done:
            raise UserError(self.env._("Stock moves could not be validated: %s",
                                       ", ".join(not_done.product_id.mapped("display_name"))))

        # stock date = document date (journal entries already use it via force_period_date)
        if self.date != fields.Date.context_today(self):
            all_moves.write({"date": fields.Datetime.to_datetime(self.date)})

        # actual values; safety checks so stock and accounting never diverge
        for line in lines:
            if self.doc_type == "posting":
                if cur.compare_amounts(line.move_id.value, line.amount) != 0:
                    raise UserError(self.env._("Posted value %(v)s differs from the line amount %(a)s for %(p)s.",
                                               v=line.move_id.value, a=line.amount, p=line.product_id.display_name))
            else:
                line.amount = line.move_id.value
                line.price_unit = line.amount / line.quantity if line.quantity else 0.0
            if self.doc_type == "regrading" and cur.compare_amounts(line.move_to_id.value, line.move_id.value) != 0:
                raise UserError(self.env._("Regrading value mismatch for %s.", line.product_id.display_name))
            if not line.move_id.account_move_id and not (
                    self.doc_type == "regrading" and line._fc_same_accounts()):
                if cur.compare_amounts(line.move_id.value, 0) != 0:
                    raise UserError(self.env._("No journal entry was created for %s.", line.product_id.display_name))


class FcStockDocumentLine(models.Model):
    _name = "fc.stock.document.line"
    _description = "Stock Document Line"

    document_id = fields.Many2one("fc.stock.document", required=True, ondelete="cascade", index=True)
    doc_type = fields.Selection(related="document_id.doc_type")
    state = fields.Selection(related="document_id.state")
    company_id = fields.Many2one(related="document_id.company_id")
    currency_id = fields.Many2one(related="document_id.currency_id")
    product_id = fields.Many2one("product.product", string="Product", required=True,
                                 domain="[('is_storable', '=', True)]")
    product_to_id = fields.Many2one("product.product", string="Post as",
                                    domain="[('is_storable', '=', True)]",
                                    help="Regrading: product that is posted instead of the written-off one.")
    uom_id = fields.Many2one(related="product_id.uom_id", string="Unit")
    quantity = fields.Float(required=True, default=1.0, digits="Product Unit")
    price_unit = fields.Float(string="Unit Cost", digits="Product Price")
    amount = fields.Monetary(currency_field="currency_id")
    move_id = fields.Many2one("stock.move", readonly=True, copy=False)
    move_to_id = fields.Many2one("stock.move", readonly=True, copy=False)

    def _fc_cost(self):
        return self.product_id.with_company(self.company_id or self.env.company).standard_price

    @api.onchange("product_id", "quantity")
    def _onchange_product_qty(self):
        for line in self:
            if line.doc_type == "posting":
                line.amount = line.quantity * line.price_unit
            elif line.product_id:
                line.price_unit = line._fc_cost()
                line.amount = line.quantity * line.price_unit

    @api.onchange("price_unit")
    def _onchange_price_unit(self):
        for line in self:
            if line.doc_type == "posting":
                line.amount = line.quantity * line.price_unit

    @api.onchange("amount")
    def _onchange_amount(self):
        for line in self:
            if line.doc_type == "posting" and line.quantity:
                line.price_unit = line.amount / line.quantity

    def _fc_same_accounts(self):
        self.ensure_one()
        acc_from = self.product_id._get_product_accounts()["stock_valuation"]
        acc_to = self.product_to_id._get_product_accounts()["stock_valuation"]
        return acc_from == acc_to

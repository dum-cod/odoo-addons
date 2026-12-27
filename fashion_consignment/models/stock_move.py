from odoo import api, fields, models


class StockMove(models.Model):
    _inherit = "stock.move"

    fc_document_id = fields.Many2one("fc.stock.document", string="Stock Document",
                                     index="btree_not_null", readonly=True, copy=False)
    fc_line_id = fields.Many2one("fc.stock.document.line", readonly=True, copy=False)

    @api.depends("picking_id.name", "scrap_id.name", "location_dest_usage", "is_inventory",
                 "inventory_name", "fc_document_id.name")
    def _compute_reference(self):
        super()._compute_reference()
        for move in self:
            if move.fc_document_id:
                move.reference = move.fc_document_id.name

    def _should_create_account_move(self):
        self.ensure_one()
        doc = self.fc_document_id
        if not doc:
            return super()._should_create_account_move()
        if not (self.product_id.is_storable and self.is_valued and self.product_id.valuation == "real_time"):
            return False
        if self.product_uom.is_zero(self.quantity):
            return False
        if doc.doc_type == "regrading":
            # one entry per regrading line, on the outgoing move: Dr stock of the new product,
            # Cr stock of the old one. Nothing if both use the same stock account.
            return self.is_out and not self.fc_line_id._fc_same_accounts()
        return True

    def _get_account_move_line_vals(self):
        doc = self.fc_document_id
        if not doc:
            return super()._get_account_move_line_vals()
        stock_acc = self.product_id._get_product_accounts()["stock_valuation"]
        if doc.doc_type == "writeoff":
            debit_acc, credit_acc = doc.account_id, stock_acc
        elif doc.doc_type == "posting":
            debit_acc, credit_acc = stock_acc, doc.account_id
        else:
            debit_acc = self.fc_line_id.product_to_id._get_product_accounts()["stock_valuation"]
            credit_acc = stock_acc
        value = self._get_aml_value()
        name = "%s - %s" % (self.reference, self.product_id.display_name)
        return [{
            "account_id": credit_acc.id,
            "name": name,
            "debit": 0,
            "credit": value,
            "product_id": self.product_id.id,
        }, {
            "account_id": debit_acc.id,
            "name": name,
            "debit": value,
            "credit": 0,
            "product_id": self.product_id.id,
        }]

"""Subcontractor-wide bills of materials.

A Subcontracting BoM with an empty Product applies to every product received from its
subcontractors (optionally limited to some product categories). Precedence, as in standard
Odoo: a BoM for the exact variant, then a BoM for the product, then the subcontractor-wide one.

Odoo's subcontracting and manufacturing code expects every BoM used in an order to have a
product. So when no product BoM exists, the wide BoM is copied for that product the first
time it is needed (subcontracting receipt confirmation). The copy is a normal BoM, linked to
its source; changes to the source are pushed to the copies that were not edited by hand.
Archive a copy to switch the wide BoM off for that product.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain

SYNC_FIELDS = ("bom_line_ids", "subcontractor_ids", "product_qty", "product_uom_id", "consumption")


class MrpBom(models.Model):
    _inherit = "mrp.bom"

    product_tmpl_id = fields.Many2one(required=False)
    fc_categ_ids = fields.Many2many(
        "product.category", "fc_mrp_bom_categ_rel", "bom_id", "categ_id", string="Product Categories",
        help="Subcontractor-wide BoM (empty Product): apply only to products of these categories "
             "(and their subcategories). Empty = all products of the subcontractors.")
    fc_generated_from_id = fields.Many2one("mrp.bom", string="Generated From", readonly=True,
                                           copy=False, index="btree_not_null", ondelete="set null")
    fc_generated_ids = fields.One2many("mrp.bom", "fc_generated_from_id", string="Generated BoMs")
    fc_generated_count = fields.Integer(compute="_compute_fc_generated_count", string="Applied to Products")
    fc_detached = fields.Boolean(string="Edited by Hand", copy=False, readonly=True,
                                 help="This copy was edited by hand and is no longer updated from its source.")

    def _compute_fc_generated_count(self):
        for bom in self:
            bom.fc_generated_count = len(bom.with_context(active_test=False).fc_generated_ids)

    def action_fc_view_generated(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Products using %s", self.display_name),
            "res_model": "mrp.bom",
            "view_mode": "list,form",
            "domain": [("fc_generated_from_id", "=", self.id)],
            "context": {"active_test": False},
        }

    def unlink(self):
        if self.with_context(active_test=False).filtered(lambda b: not b.product_tmpl_id and b.fc_generated_ids):
            raise UserError(self.env._(
                "This subcontractor-wide BoM is already used for some products. Archive it instead: "
                "it will stop applying to all of them, and history stays intact."))
        return super().unlink()

    @api.constrains("product_tmpl_id", "type", "subcontractor_ids", "code")
    def _fc_check_wide_bom(self):
        for bom in self:
            if bom.product_tmpl_id:
                continue
            if bom.type != "subcontract" or not bom.subcontractor_ids:
                raise ValidationError(self.env._(
                    "Product can be left empty only on a Subcontracting BoM with subcontractors: "
                    "it then applies to all their products."))
            if not bom.code:
                raise ValidationError(self.env._(
                    "Give the subcontractor-wide BoM a Reference, e.g. 'Packaging'."))

    # ------------------------------------------------------------------ lookup
    def _bom_subcontract_find(self, product, picking_type=None, company_id=False, bom_type="subcontract",
                              subcontractor=False):
        bom = super()._bom_subcontract_find(product, picking_type=picking_type, company_id=company_id,
                                            bom_type=bom_type, subcontractor=subcontractor)
        if bom or not subcontractor or bom_type != "subcontract" or len(product) != 1:
            return bom
        # an archived copy means the wide BoM was switched off for this product
        if self.with_context(active_test=False).search_count([
                ("product_tmpl_id", "=", product.product_tmpl_id.id), ("type", "=", "subcontract"),
                ("active", "=", False), ("fc_generated_from_id", "!=", False),
                ("subcontractor_ids", "parent_of", subcontractor.ids)], limit=1):
            return bom
        wide = self._fc_wide_bom_find(product, picking_type, company_id, subcontractor)
        return wide._fc_materialize(product.product_tmpl_id) if wide else bom

    def _fc_wide_bom_find(self, product, picking_type, company_id, subcontractor):
        domain = Domain([("product_tmpl_id", "=", False), ("type", "=", "subcontract"), ("active", "=", True),
                         ("subcontractor_ids", "parent_of", subcontractor.ids)])
        company_id = company_id or self.env.context.get("company_id")
        if company_id:
            domain &= Domain("company_id", "in", [False, company_id])
        if picking_type:
            domain &= Domain("picking_type_id", "in", [picking_type.id, False])
        for wide in self.search(domain, order="sequence, id"):
            if product in wide.bom_line_ids.product_id:
                continue  # a component can never be its own finished product
            if wide.fc_categ_ids and not product.categ_id.filtered_domain(
                    [("id", "child_of", wide.fc_categ_ids.ids)]):
                continue
            return wide
        return self.browse()

    def _fc_materialize(self, template):
        self.ensure_one()
        existing = self.search([("fc_generated_from_id", "=", self.id), ("product_tmpl_id", "=", template.id)],
                               limit=1)
        if existing:
            return existing
        return self.with_context(fc_sync=True).copy({
            "product_tmpl_id": template.id,
            "product_id": False,
            "fc_generated_from_id": self.id,
            "fc_categ_ids": [(5, 0, 0)],
            "product_uom_id": template.uom_id.id,
        })

    # ------------------------------------------------------------------ sync
    def _fc_sync_vals(self):
        self.ensure_one()
        return {
            "bom_line_ids": [(5, 0, 0)] + [(0, 0, {
                "product_id": line.product_id.id,
                "product_qty": line.product_qty,
                "product_uom_id": line.product_uom_id.id,
                "sequence": line.sequence,
            }) for line in self.bom_line_ids],
            "subcontractor_ids": [(6, 0, self.subcontractor_ids.ids)],
            "product_qty": self.product_qty,
            "consumption": self.consumption,
        }

    def _fc_push_to_copies(self):
        """Push the content of subcontractor-wide BoMs to their copies not edited by hand."""
        for source in self.with_context(active_test=False).filtered(
                lambda b: not b.product_tmpl_id and b.fc_generated_ids):
            copies = source.with_context(active_test=False).fc_generated_ids.filtered(lambda c: not c.fc_detached)
            if copies:
                sync = source._fc_sync_vals()
                sync.pop("product_uom_id", None)
                copies.with_context(fc_sync=True).write(sync)

    def _fc_mark_detached(self):
        self.filtered("fc_generated_from_id").with_context(fc_sync=True).write({"fc_detached": True})

    @api.depends("code", "product_tmpl_id")
    def _compute_display_name(self):
        super()._compute_display_name()
        for bom in self:
            if not bom.product_tmpl_id:
                bom.display_name = self.env._("%s (all products)", bom.code or "")

    def write(self, vals):
        if self.env.context.get("fc_sync"):
            return super().write(vals)
        if "bom_line_ids" in vals:
            self._fc_mark_detached()
        res = super().write(vals)
        if "active" in vals:
            for source in self.with_context(active_test=False).filtered(
                    lambda b: not b.product_tmpl_id and b.fc_generated_ids):
                source.with_context(active_test=False).fc_generated_ids.filtered(
                    lambda c: not c.fc_detached).with_context(fc_sync=True).write({"active": vals["active"]})
        if any(f in vals for f in SYNC_FIELDS):
            self._fc_push_to_copies()
        return res


class MrpBomLine(models.Model):
    _inherit = "mrp.bom.line"

    # Line edits made directly on lines (not through the BoM form) are synced as well

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        if not self.env.context.get("fc_sync"):
            lines.bom_id._fc_mark_detached()
            lines.bom_id._fc_push_to_copies()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get("fc_sync"):
            self.bom_id._fc_mark_detached()
            self.bom_id._fc_push_to_copies()
        return res

    def unlink(self):
        boms = self.bom_id
        res = super().unlink()
        if not self.env.context.get("fc_sync"):
            boms.exists()._fc_mark_detached()
            boms.exists()._fc_push_to_copies()
        return res

from odoo import api, fields, models


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    @api.depends("product_qty", "product_uom_id", "company_id", "order_id.partner_id")
    def _compute_price_unit_and_date_planned_and_name(self):
        super()._compute_price_unit_and_date_planned_and_name()
        for line in self:
            if not line.product_id or line.display_type or line.qty_invoiced or not line.company_id:
                continue
            # price typed by hand: standard Odoo keeps it, so do we
            if line.technical_price_unit != line.price_unit:
                continue
            line.discount = 0.0
            line._reset_price_unit(line._fc_default_price_unit())

    def _fc_default_price_unit(self):
        """Last receipt price of the product from any vendor (net of discount),
        otherwise a share of the variant sales price set in Purchase settings. Returned in the line currency and UoM."""
        self.ensure_one()
        product = self.product_id
        company = self.company_id
        date = self.order_id.date_order or fields.Date.context_today(self)
        last_move = self.env["stock.move"].search([
            ("product_id", "=", product.id),
            ("state", "=", "done"),
            ("purchase_line_id", "!=", False),
            ("picking_type_id.code", "=", "incoming"),
            ("company_id", "=", company.id),
        ], order="date desc, id desc", limit=1)
        if last_move:
            pol = last_move.purchase_line_id
            price = pol.price_unit * (1 - (pol.discount or 0.0) / 100.0)
            price = pol.product_uom_id._compute_price(price, product.uom_id)
            price = pol.currency_id._convert(price, company.currency_id, company, pol.date_order or date)
        else:
            price = product.lst_price * (company.fc_po_fallback_rate or 0.0) / 100.0
        price = product.uom_id._compute_price(price, self.product_uom_id or product.uom_id)
        return company.currency_id._convert(price, self.currency_id or company.currency_id, company, date)

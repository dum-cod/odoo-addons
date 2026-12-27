from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    fc_is_consignment = fields.Boolean(compute="_compute_fc_is_consignment",
                                       help="Goods sent to or returned from a consignee (a warehouse marked as Consignment Warehouse).")

    @api.depends("location_id.warehouse_id.fc_consignment", "location_dest_id.warehouse_id.fc_consignment")
    def _compute_fc_is_consignment(self):
        for picking in self:
            locations = picking.location_id | picking.location_dest_id
            picking.fc_is_consignment = any(loc.warehouse_id.fc_consignment for loc in locations)

    def do_print_picking(self):
        if self and all(self.mapped("fc_is_consignment")):
            self.write({"printed": True})
            return self.env.ref("fashion_consignment.action_report_consignment_note").report_action(self)
        return super().do_print_picking()

    def _fc_consignment_lines(self):
        """Lines for the Consignment Note: price from the contact's pricelist
        of the consignee and the recommended retail price."""
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id
        pricelist = partner.property_product_pricelist
        currency = pricelist.currency_id or self.company_id.currency_id
        lines = []
        for move in self.move_ids.filtered(lambda m: m.state != "cancel"):
            qty = move.quantity if move.state == "done" else move.product_uom_qty
            if not qty:
                continue
            product = move.product_id.with_company(self.company_id)
            price = pricelist._get_product_price(product, qty, uom=move.product_uom) if pricelist else product.lst_price
            retail = product.lst_price
            lines.append({
                "product": product.display_name,
                "qty": qty,
                "uom": move.product_uom.name,
                "price": price,
                "amount": currency.round(price * qty),
                "retail": retail,
                "retail_amount": currency.round(retail * qty),
            })
        return {
            "lines": lines,
            "currency": currency,
            "pricelist": pricelist,
            "qty": sum(l["qty"] for l in lines),
            "amount": sum(l["amount"] for l in lines),
            "retail_amount": sum(l["retail_amount"] for l in lines),
        }

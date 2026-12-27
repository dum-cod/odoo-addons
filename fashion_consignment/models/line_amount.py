"""Editable line amount on purchase, sale and invoice lines.

Price changes the amount (qty x price); the amount changes the price (amount / qty).
The amount is the master: Odoo 19 stores price_unit on these lines without rounding
(min_display_digits, NUMERIC column), so 100 / 3 keeps all digits and qty x price
rounds back to exactly 100.00 in the line subtotal, taxes and journal entries.
"""
from odoo import api, fields, models

HELP = "Quantity x Price (after discount, before taxes). Editing it recalculates the price."


def _amount(line, qty):
    value = qty * line.price_unit * (1 - (line.discount or 0.0) / 100.0)
    return line.currency_id.round(value) if line.currency_id else value


def _price(line, qty):
    factor = qty * (1 - (line.discount or 0.0) / 100.0)
    return line.fc_amount / factor if factor else 0.0


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    fc_amount = fields.Monetary(string="Line Amount", currency_field="currency_id", help=HELP,
                                compute="_compute_fc_amount", inverse="_inverse_fc_amount", readonly=False)

    @api.depends("product_qty", "price_unit", "discount", "currency_id")
    def _compute_fc_amount(self):
        for line in self:
            line.fc_amount = _amount(line, line.product_qty)

    def _inverse_fc_amount(self):
        for line in self:
            if line.product_qty and not line.display_type:
                line.price_unit = _price(line, line.product_qty)

    @api.onchange("fc_amount")
    def _onchange_fc_amount(self):
        self._inverse_fc_amount()


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    fc_amount = fields.Monetary(string="Line Amount", currency_field="currency_id", help=HELP,
                                compute="_compute_fc_amount", inverse="_inverse_fc_amount", readonly=False)

    @api.depends("product_uom_qty", "price_unit", "discount", "currency_id")
    def _compute_fc_amount(self):
        for line in self:
            line.fc_amount = _amount(line, line.product_uom_qty)

    def _inverse_fc_amount(self):
        for line in self:
            if line.product_uom_qty and not line.display_type:
                line.price_unit = _price(line, line.product_uom_qty)

    @api.onchange("fc_amount")
    def _onchange_fc_amount(self):
        self._inverse_fc_amount()


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    fc_amount = fields.Monetary(string="Line Amount", currency_field="currency_id", help=HELP,
                                compute="_compute_fc_amount", inverse="_inverse_fc_amount", readonly=False)

    @api.depends("quantity", "price_unit", "discount", "currency_id")
    def _compute_fc_amount(self):
        for line in self:
            line.fc_amount = _amount(line, line.quantity)

    def _inverse_fc_amount(self):
        for line in self:
            if line.display_type == "product" and line.quantity:
                line.price_unit = _price(line, line.quantity)

    @api.onchange("fc_amount")
    def _onchange_fc_amount(self):
        self._inverse_fc_amount()

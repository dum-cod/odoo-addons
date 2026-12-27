from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    fc_po_fallback_rate = fields.Float(
        string="Purchase Price Fallback (%)", default=30.0,
        help="Purchase order lines take the last receipt price of the product. "
             "When the product was never received, this share of its sales price is used.")

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    fc_po_fallback_rate = fields.Float(related="company_id.fc_po_fallback_rate", readonly=False)

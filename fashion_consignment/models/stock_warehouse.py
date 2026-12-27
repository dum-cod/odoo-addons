from odoo import fields, models


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    fc_consignment = fields.Boolean(
        string="Consignment Warehouse",
        help="Stock held by consignees (one location per consignee). Transfers to and from "
             "this warehouse print the Consignment Note.")

from odoo import models


class ProductTemplateAttributeValue(models.Model):
    _inherit = "product.template.attribute.value"

    def _filter_single_value_lines(self):
        """Standard Odoo hides attribute values of lines that have only one value
        (e.g. "Summer Dress" instead of "Summer Dress (S, Black)").
        Keep them, so size and color are always visible in product names."""
        return self

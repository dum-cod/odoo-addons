from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestFashionConsignment(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.size = cls.env["product.attribute"].create({
            "name": "Test Size",
            "value_ids": [(0, 0, {"name": "S"})],
        })
        cls.template = cls.env["product.template"].create({
            "name": "Test Dress",
            "list_price": 1000.0,
            "is_storable": True,
            "attribute_line_ids": [(0, 0, {
                "attribute_id": cls.size.id,
                "value_ids": [(6, 0, cls.size.value_ids.ids)],
            })],
        })
        cls.product = cls.template.product_variant_ids
        cls.vendor = cls.env["res.partner"].create({"name": "Test Vendor"})

    def test_variant_always_in_name(self):
        """A single size value still shows up in the product name."""
        self.assertIn("(S)", self.product.display_name)

    def test_po_fallback_price(self):
        """A product never received gets the configured share of its sales price."""
        self.env.company.fc_po_fallback_rate = 30.0
        po = Form(self.env["purchase.order"])
        po.partner_id = self.vendor
        with po.order_line.new() as line:
            line.product_id = self.product
            line.product_qty = 2
        order = po.save()
        self.assertAlmostEqual(order.order_line.price_unit, 300.0, places=2)

    def test_line_amount_drives_price(self):
        """Typing the line amount recalculates the unit price."""
        order = self.env["purchase.order"].create({
            "partner_id": self.vendor.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_qty": 3})],
        })
        line = order.order_line
        line.fc_amount = 1000.0
        self.assertAlmostEqual(line.price_unit * 3, 1000.0, places=6)
        self.assertAlmostEqual(order.amount_untaxed, 1000.0, places=2)

    def test_consignment_flag(self):
        """Transfers into a consignment warehouse are recognised as consignment."""
        warehouse = self.env["stock.warehouse"].create({
            "name": "Test Consignees", "code": "TCN", "fc_consignment": True,
        })
        own = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id),
                                                  ("id", "!=", warehouse.id)], limit=1)
        picking = self.env["stock.picking"].create({
            "picking_type_id": own.int_type_id.id,
            "location_id": own.lot_stock_id.id,
            "location_dest_id": warehouse.lot_stock_id.id,
        })
        self.assertTrue(picking.fc_is_consignment)


@tagged("post_install", "-at_install")
class TestStockDocuments(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        if not env.company.account_stock_journal_id:
            env.company.account_stock_journal_id = env["account.journal"].create({
                "name": "Test Stock Journal", "code": "TSTJ", "type": "general"})
        Account = env["account.account"]
        cls.valuation = Account.create({
            "name": "Test Stock Valuation", "code": "TSTVAL", "account_type": "asset_current"})
        cls.expense = Account.create({
            "name": "Test Stock Loss", "code": "TSTEXP", "account_type": "expense"})
        cls.categ = env["product.category"].create({
            "name": "Test Clothes",
            "property_cost_method": "fifo",
            "property_valuation": "real_time",
            "property_stock_valuation_account_id": cls.valuation.id,
        })
        cls.black, cls.sand, cls.shirt = env["product.product"].create([
            {"name": name, "is_storable": True, "categ_id": cls.categ.id}
            for name in ("Black", "Sand", "Shirt")])
        cls.stock = env["stock.warehouse"].search(
            [("company_id", "=", env.company.id)], limit=1).lot_stock_id

    def _document(self, doc_type, **line):
        document = self.env["fc.stock.document"].create({
            "doc_type": doc_type,
            "location_id": self.stock.id,
            "account_id": False if doc_type == "regrading" else self.expense.id,
            "line_ids": [(0, 0, line)],
        })
        document.action_validate()
        return document

    def _ledger(self):
        lines = self.env["account.move.line"].search([
            ("account_id", "=", self.valuation.id), ("parent_state", "=", "posted")])
        return sum(lines.mapped("balance"))

    def test_stock_and_ledger_stay_equal(self):
        """Posting, write-off and regrading keep stock value equal to the ledger."""
        self._document("posting", product_id=self.black.id, quantity=3, amount=100.0)
        self.assertEqual(self.black.qty_available, 3)
        self.assertAlmostEqual(self._ledger(), 100.0, places=2)

        write_off = self._document("writeoff", product_id=self.black.id, quantity=1)
        self.assertAlmostEqual(write_off.amount_total, 33.33, places=2)
        self.assertAlmostEqual(self._ledger(), 66.67, places=2)

        self._document("regrading", product_id=self.black.id, product_to_id=self.sand.id, quantity=1)
        self.assertEqual(self.black.qty_available, 1)
        self.assertEqual(self.sand.qty_available, 1)
        self.env.invalidate_all()
        # 100 / 3 is not a whole number of cents: Odoo rounds the value of each product
        self.assertAlmostEqual(self.black.total_value + self.sand.total_value, self._ledger(), delta=0.011)

    def test_not_enough_stock(self):
        with self.assertRaises(UserError):
            self._document("writeoff", product_id=self.black.id, quantity=1)

    def test_shared_packaging_in_cost(self):
        """One subcontracting BoM without a product adds packaging to the cost of a received item."""
        workshop = self.env["res.partner"].create({"name": "Test Workshop"})
        bag = self.env["product.product"].create({
            "name": "Bag", "is_storable": True, "categ_id": self.categ.id, "standard_price": 2.0})
        shared = self.env["mrp.bom"].create({
            "code": "Packaging",
            "type": "subcontract",
            "subcontractor_ids": [(6, 0, workshop.ids)],
            "bom_line_ids": [(0, 0, {"product_id": bag.id, "product_qty": 1})],
        })
        order = self.env["purchase.order"].create({
            "partner_id": workshop.id,
            "order_line": [(0, 0, {"product_id": self.shirt.id, "product_qty": 5, "price_unit": 10.0,
                                   "tax_ids": [(5, 0, 0)]})],
        })
        order.button_confirm()
        self.env["stock.quant"]._update_available_quantity(
            bag, workshop.property_stock_subcontractor or self.env.company.subcontracting_location_id, 5)
        receipt = order.picking_ids
        receipt.move_ids.quantity = 5
        receipt.move_ids.picked = True
        receipt.button_validate()
        self.assertEqual(receipt.state, "done")
        self.assertEqual(shared.fc_generated_count, 1)
        self.env.invalidate_all()
        self.assertAlmostEqual(self.shirt.standard_price, 12.0, places=2)

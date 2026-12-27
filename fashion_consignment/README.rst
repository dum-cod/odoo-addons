===================
Fashion Consignment
===================

Tools for fashion brands that sell through consignees and work with sewing
subcontractors, for Odoo 19 Community.

Configuration
=============

* Inventory > Configuration > Warehouses: tick *Consignment Warehouse* on the
  warehouse that holds consignee stock (one location per consignee).
* Give each consignee a pricelist with their consignment price.
* Purchase > Configuration > Settings > Fashion Consignment: set the share of
  the sales price used for products that were never received (default 30%).
* Product categories used with the stock documents need automated (real time)
  inventory valuation and a stock valuation account.

Usage
=====

* Inventory > Operations > Adjustments > Write-offs / Postings / Regradings.
* Manufacturing > Bills of Materials: create a Subcontracting BoM without a
  product, with subcontractors and a reference, to apply it to all products of
  those subcontractors.
* Print on a consignment transfer prints the Consignment Note.

License
=======

LGPL-3, see LICENSE.

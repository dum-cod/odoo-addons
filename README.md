# Odoo modules by Wellrun Labs

Free modules for Odoo 19 Community. License: LGPL-3.

## Fashion Consignment

For clothing brands that sell through shops on consignment and sew with subcontractors.

![A transfer to a shop and its printed consignment note](fashion_consignment/static/description/odoo-consignment.png)

- **Consignment note.** Prints from the transfer, with the shop price and the retail price.
- **Stock documents.** Write-off, surplus and regrading. One document moves the stock and posts the journal entry.
- **Shared packaging.** One list of labels, tags and bags goes into the cost of every item a subcontractor sews.
- **Editable line totals.** Type the total, the unit price is worked out, and the document matches the supplier invoice.
- **Purchase prices.** New lines take the last received price.

![Regrading document](fashion_consignment/static/description/odoo-regrading.png)

### Install

1. Copy the `fashion_consignment` folder to your addons path.
2. Restart Odoo, open Apps, update the list and install **Fashion Consignment**.

The stock documents need perpetual inventory valuation on the product category. Products with lots or serial numbers are not supported in them.

### Tests

```
odoo-bin -d test_db -i fashion_consignment --test-tags /fashion_consignment --stop-after-init
```

## Contact

Built by [Wellrun Labs](https://wellrunlabs.com). Need something similar for your business? hello@wellrunlabs.com

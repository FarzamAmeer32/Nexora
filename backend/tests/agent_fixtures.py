"""Source data for agent tests: every case the business question has to handle."""
from app.db.models import ConnectorType as CT

CUSTOMERS = [
    {"client_id": "C-1001", "full_name": "Hamza Qureshi", "company_name": "Qureshi Traders", "city": "Lahore"},    # high + unpaid
    {"client_id": "C-1002", "full_name": "Sana Malik", "company_name": "Malik Textiles", "city": "Faisalabad"},     # high, only invalid unpaid
    {"client_id": "C-1003", "full_name": "Usman Tariq", "company_name": "Tariq Store", "city": "Multan"},          # below threshold
    {"client_id": "C-1004", "full_name": "Mehwish Iqbal", "company_name": "Iqbal Pharma", "city": "Karachi"},      # high + 2 unpaid
    {"client_id": "C-1006", "full_name": "Nadia Hussain", "company_name": "Hussain Foods", "city": "Karachi"},     # high, no invoices
    {"client_id": "C-1007", "full_name": "Omar Siddiqui", "company_name": "Siddiqui Logistics", "city": "Rawalpindi"},  # just above, partially paid
    {"client_id": "C-1009", "full_name": "Kamran Sheikh", "company_name": None, "city": "Peshawar"},               # no orders
]

ORDERS = [
    {"_id": "o1", "order_no": "PO-5001", "client_ref": "C-1001", "total_amount": 60000, "order_date": "2026-01-10T00:00:00"},
    {"_id": "o2", "order_no": "PO-5002", "client_ref": "C-1001", "total_amount": 55000, "order_date": "2026-02-14T00:00:00"},
    {"_id": "o3", "order_no": "PO-5003", "client_ref": "C-1002", "total_amount": 150000, "order_date": "2026-01-22T00:00:00"},
    {"_id": "o4", "order_no": "PO-5004", "client_ref": "C-1003", "total_amount": 25000, "order_date": "2026-03-03T00:00:00"},
    {"_id": "o5", "order_no": "PO-5005", "client_ref": "C-1003", "total_amount": 15000, "order_date": "2026-04-19T00:00:00"},
    {"_id": "o6", "order_no": "PO-5006", "client_ref": "c-1004 ", "total_amount": 90000, "order_date": "2026-02-01T00:00:00"},
    {"_id": "o7", "order_no": "PO-5007", "client_ref": "C-1004", "total_amount": 120000, "order_date": "2026-05-08T00:00:00"},
    {"_id": "o8", "order_no": "PO-5008", "client_ref": "C-1006", "total_amount": 120000, "order_date": "2026-03-27T00:00:00"},
    {"_id": "o9", "order_no": "PO-5009", "client_ref": "C-1007", "total_amount": 101000, "order_date": "2026-06-11T00:00:00"},
    {"_id": "o10", "order_no": "PO-5013", "client_ref": "C-1003", "total_amount": "pending", "order_date": "2026-08-20T00:00:00"},
    {"_id": "o11", "order_no": "PO-5014", "total_amount": 30000, "order_date": "2026-09-01T00:00:00"},
    {"_id": "o12", "order_no": "PO-5015", "client_ref": "C-9999", "total_amount": 500000, "order_date": "2026-09-14T00:00:00"},
]

INVOICES = [
    {"invoiceNumber": "INV-9001", "accountHolderId": "C-1001", "amountDue": 60000, "status": "paid", "dueDate": "2026-02-11"},
    {"invoiceNumber": "INV-9002", "accountHolderId": "C-1001", "amountDue": 55000, "status": "unpaid", "dueDate": "2026-03-18"},
    {"invoiceNumber": "INV-9003", "accountHolderId": "C-1002", "amountDue": 150000, "status": "paid", "dueDate": "2026-02-23"},
    {"invoiceNumber": "INV-9004", "accountHolderId": "C-1003", "amountDue": 25000, "status": "unpaid", "dueDate": "2026-04-04"},
    {"invoiceNumber": "INV-9005", "accountHolderId": "C-1004", "amountDue": 90000, "status": "unpaid", "dueDate": "2026-03-05"},
    {"invoiceNumber": "INV-9006", "accountHolderId": "C-1004", "amountDue": 120000, "status": "UNPAID", "dueDate": "2026-06-09"},
    {"invoiceNumber": "INV-9008", "accountHolderId": "C-1007", "amountDue": 101000, "status": "partially_paid", "dueDate": "2026-07-13"},
    {"invoiceNumber": "INV-9009", "accountHolderId": "C-1009", "amountDue": 45000, "status": "unpaid", "dueDate": "2026-08-01"},
    {"invoiceNumber": "INV-9012", "accountHolderId": "C-1002", "status": "unpaid", "dueDate": "2026-10-10"},
    {"invoiceNumber": "INV-9013", "accountHolderId": "C-9999", "amountDue": 999999, "status": "unpaid", "dueDate": "2026-10-10"},
]

AGENT_DATA = {
    CT.postgres: ("clients", "table", ["client_id"], CUSTOMERS),
    CT.mongodb: ("purchases", "collection", ["_id"], ORDERS),
    CT.rest_api: ("invoices", "endpoint", ["invoiceNumber"], INVOICES),
}

QUESTION = "Show me customers who have purchased more than Rs. 100,000 and have unpaid invoices."

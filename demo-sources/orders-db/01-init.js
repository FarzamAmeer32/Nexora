// Demo order store (MongoDB). Local development data only.
// Creates sales.purchases and a read-only user that Nexora uses to connect.
// Runs once, when the volume is first created.
const sales = db.getSiblingDB("sales");

sales.createUser({
  user: process.env.ORDERS_MONGO_READER_USER || "nexora_reader",
  pwd: process.env.ORDERS_MONGO_READER_PASSWORD,
  roles: [{ role: "read", db: "sales" }],
});

const d = (s) => new Date(s);
sales.purchases.insertMany([
  { order_no: "PO-5001", client_ref: "C-1001", total_amount: 60000,  currency: "PKR", order_date: d("2026-01-10"), channel: "field_sales", line_items: 12 },
  { order_no: "PO-5002", client_ref: "C-1001", total_amount: 55000,  currency: "PKR", order_date: d("2026-02-14"), channel: "online",      line_items: 7 },
  { order_no: "PO-5003", client_ref: "C-1002", total_amount: 150000, currency: "PKR", order_date: d("2026-01-22"), channel: "field_sales", line_items: 30 },
  { order_no: "PO-5004", client_ref: "C-1003", total_amount: 25000,  currency: "PKR", order_date: d("2026-03-03"), channel: "online",      line_items: 4 },
  { order_no: "PO-5005", client_ref: "C-1003", total_amount: 15000,  currency: "PKR", order_date: d("2026-04-19"), channel: "online",      line_items: 2 },
  { order_no: "PO-5006", client_ref: "C-1004", total_amount: 90000,  currency: "PKR", order_date: d("2026-02-01"), channel: "field_sales", line_items: 18 },
  { order_no: "PO-5007", client_ref: "C-1004", total_amount: 120000, currency: "PKR", order_date: d("2026-05-08"), channel: "field_sales", line_items: 25 },
  { order_no: "PO-5008", client_ref: "C-1006", total_amount: 120000, currency: "PKR", order_date: d("2026-03-27"), channel: "partner",     line_items: 20 },
  { order_no: "PO-5009", client_ref: "C-1007", total_amount: 101000, currency: "PKR", order_date: d("2026-06-11"), channel: "online",      line_items: 16 },
  { order_no: "PO-5010", client_ref: "c-1008 ", total_amount: 45000, currency: "PKR", order_date: d("2026-06-30"), channel: "online",      line_items: 6 },
  { order_no: "PO-5011", client_ref: "C-1010", total_amount: 75000,  currency: "PKR", order_date: d("2026-07-15"), channel: "field_sales", line_items: 9 },
  { order_no: "PO-5012", client_ref: "C-1010", total_amount: 40000,  currency: "PKR", order_date: d("2026-08-02"), channel: "partner",     line_items: 5 },
  // Deliberately problematic records, so validation has something to catch:
  { order_no: "PO-5013", client_ref: "C-1005", total_amount: "pending", currency: "PKR", order_date: d("2026-08-20"), channel: "online", line_items: 3 },
  { order_no: "PO-5014",                       total_amount: 30000,  currency: "PKR", order_date: d("2026-09-01"), channel: "online",      line_items: 4 },
  { order_no: "PO-5015", client_ref: "C-9999", total_amount: 50000,  currency: "PKR", order_date: d("2026-09-14"), channel: "partner",     line_items: 8 },
]);
sales.purchases.createIndex({ order_no: 1 }, { unique: true });
sales.purchases.createIndex({ client_ref: 1 });

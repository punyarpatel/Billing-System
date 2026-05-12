#!/usr/bin/env python3
"""
Retail Billing System (Tkinter) with required customer email and automatic emailing of invoices.
Save as: main.py
Run: python main.py
"""

import os
import sys
import json
import csv
import uuid
import re
import smtplib
from datetime import datetime
from email.message import EmailMessage
import tkinter as tk
from tkinter import ttk, messagebox

# ---------------- resource helper (for PyInstaller) ----------------
def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS  # type: ignore[attr-defined]
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

# ---------------- configuration & files ----------------
APP_DIR = os.path.abspath(os.path.dirname(sys.argv[0]))
PRODUCTS_FILE = os.path.join(APP_DIR, "products.json")
SMTP_CONFIG_FILE = os.path.join(APP_DIR, "smtp_config.json")
INVOICE_DIR = os.path.join(APP_DIR, "invoices")
ASSETS_DIR = resource_path("assets")  # packaged assets (if any)
LOGO_PATH = os.path.join(ASSETS_DIR, "logo.png")  # optional logo path

os.makedirs(INVOICE_DIR, exist_ok=True)

TAX_RATE = 0.12
DEFAULT_DISCOUNT = 0.0
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Optional fallback credentials (you can leave blank and use SMTP Settings in-app)
SENDER_EMAIL = "manthanpatel0808@gmail.com"
SENDER_APP_PASSWORD = "fxgt evkk asck wdzt"  # only as fallback — recommended to set via SMTP Settings

# ---------------- product helpers ----------------
def ensure_products_file():
    if not os.path.exists(PRODUCTS_FILE):
        sample_products = [ 
            {"code": "P1001", "name": "Blue Pen", "price": 12.50, "stock": 120},
            {"code": "P1002", "name": "Notebook A4", "price": 55.00, "stock": 80},
            {"code": "P1003", "name": "Stapler", "price": 150.00, "stock": 35},
            {"code": "P1004", "name": "Highlighter (Set)", "price": 40.00, "stock": 60},
            {"code": "P1005", "name": "Calculator", "price": 450.00, "stock": 20},
        ]
        try:
            with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
                json.dump(sample_products, f, indent=2)
        except Exception as e:
            print("Error creating products file:", e)

def load_products():
    ensure_products_file()
    try:
        with open(PRODUCTS_FILE, "r", encoding="utf-8") as f:
            arr = json.load(f)
            return {p["code"]: p for p in arr}
    except Exception as e:
        print("Failed to load products:", e)
        return {}

def save_products(products_dict):
    arr = list(products_dict.values())
    try:
        with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
            json.dump(arr, f, indent=2)
    except Exception as e:
        print("Failed to save products:", e)

def format_currency(x):
    try:
        return f"₹{x:,.2f}"
    except Exception:
        return f"{x:.2f}"

# ---------------- SMTP config persistence ----------------
def load_smtp_config():
    if os.path.exists(SMTP_CONFIG_FILE):
        try:
            with open(SMTP_CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_smtp_config(cfg):
    try:
        with open(SMTP_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception as e:
        print("Failed to save SMTP config:", e)

# ---------------- Main App ----------------
class BillingApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Retail Billing System")
        # Fixed-size-ish window (not responsive) per your request
        self.root.geometry("1000x650")
        self.root.minsize(1000, 650)
        # Data
        self.products = load_products()
        self.cart = {}
        self.discount_pct = tk.DoubleVar(value=DEFAULT_DISCOUNT)
        self.tax_rate = tk.DoubleVar(value=TAX_RATE * 100)
        # UI state variables
        self.search_var = tk.StringVar()
        self.qty_var = tk.IntVar(value=1)
        self.email_var = tk.StringVar()
        # Build UI
        self._build_ui()
        self._refresh_product_list()
        os.makedirs(INVOICE_DIR, exist_ok=True)

    def _build_ui(self):
        # top frame: search / qty / add
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill="x")

        ttk.Label(top, text="Search (code or name):").grid(row=0, column=0, sticky="w")
        search_entry = ttk.Entry(top, textvariable=self.search_var, width=30)
        search_entry.grid(row=0, column=1, sticky="w", padx=(4, 10))
        search_entry.bind("<KeyRelease>", lambda e: self._refresh_product_list())

        ttk.Label(top, text="Quantity:").grid(row=0, column=2)
        ttk.Entry(top, textvariable=self.qty_var, width=6).grid(row=0, column=3, padx=(4,10))

        ttk.Button(top, text="Add to Cart", command=self._add_to_cart_from_selection).grid(row=0, column=4, padx=4)
        ttk.Button(top, text="New Product", command=self._open_new_product_window).grid(row=0, column=5, padx=4)

        # left: products (fixed)
        left_frame = ttk.LabelFrame(self.root, text="Products", padding=8)
        left_frame.pack(side="left", fill="both", expand=True, padx=8, pady=8)

        columns = ("code", "name", "price", "stock")
        self.prod_tree = ttk.Treeview(left_frame, columns=columns, show="headings", height=22)
        self.prod_tree.heading("code", text="Code")
        self.prod_tree.heading("name", text="Name")
        self.prod_tree.heading("price", text="Price")
        self.prod_tree.heading("stock", text="Stock")
        # fixed widths (non-responsive)
        self.prod_tree.column("code", width=100, anchor="w")
        self.prod_tree.column("name", width=360, anchor="w")
        self.prod_tree.column("price", width=90, anchor="e")
        self.prod_tree.column("stock", width=80, anchor="center")
        self.prod_tree.pack(fill="both", expand=True)
        self.prod_tree.bind("<Double-1>", lambda e: self._add_to_cart_from_selection())

        # right: cart & billing (fixed)
        right_frame = ttk.LabelFrame(self.root, text="Cart / Invoice", padding=8)
        right_frame.pack(side="right", fill="y", padx=8, pady=8)

        cart_cols = ("code", "name", "qty", "unit", "subtotal")
        self.cart_tree = ttk.Treeview(right_frame, columns=cart_cols, show="headings", height=14)
        for c in cart_cols:
            self.cart_tree.heading(c, text=c.upper())
        # fixed widths
        self.cart_tree.column("code", width=80, anchor="w")
        self.cart_tree.column("name", width=200, anchor="w")
        self.cart_tree.column("qty", width=60, anchor="center")
        self.cart_tree.column("unit", width=80, anchor="e")
        self.cart_tree.column("subtotal", width=100, anchor="e")
        self.cart_tree.pack(fill="both", expand=True)
        self.cart_tree.bind("<Double-1>", lambda e: self._open_edit_cart_item())

        # cart buttons
        btn_frame = ttk.Frame(right_frame)
        btn_frame.pack(fill="x", pady=(6,0))
        ttk.Button(btn_frame, text="Edit Item", command=self._open_edit_cart_item).pack(side="left", padx=4)
        ttk.Button(btn_frame, text="Remove Item", command=self._remove_selected_cart_item).pack(side="left", padx=4)
        ttk.Button(btn_frame, text="Clear Cart", command=self._clear_cart).pack(side="left", padx=4)

        # billing details (fixed layout)
        bill_frame = ttk.Frame(right_frame, padding=(0,10,0,0))
        bill_frame.pack(fill="x")

        ttk.Label(bill_frame, text="Discount (%)").grid(row=0, column=0, sticky="w")
        ttk.Entry(bill_frame, textvariable=self.discount_pct, width=6).grid(row=0, column=1, sticky="w", padx=(4,15))

        ttk.Label(bill_frame, text="Tax (%)").grid(row=0, column=2, sticky="w")
        ttk.Entry(bill_frame, textvariable=self.tax_rate, width=6).grid(row=0, column=3, sticky="w", padx=(4,15))

        ttk.Button(bill_frame, text="Recalculate", command=self._refresh_totals).grid(row=0, column=4, padx=6)

        # mandatory email field
        ttk.Label(bill_frame, text="Customer Email:").grid(row=1, column=0, sticky="w", pady=(6,0))
        ttk.Entry(bill_frame, textvariable=self.email_var, width=30).grid(row=1, column=1, columnspan=3, sticky="w", padx=(4,15), pady=(6,0))

        # totals
        self.subtotal_var = tk.StringVar(value=format_currency(0.0))
        self.discount_amt_var = tk.StringVar(value=format_currency(0.0))
        self.tax_var = tk.StringVar(value=format_currency(0.0))
        self.total_var = tk.StringVar(value=format_currency(0.0))

        rows = [
            ("Subtotal:", self.subtotal_var),
            ("Discount:", self.discount_amt_var),
            ("Tax:", self.tax_var),
            ("Grand Total:", self.total_var),
        ]
        start_row = 2
        for i,(label,var) in enumerate(rows):
            ttk.Label(bill_frame, text=label).grid(row=start_row+i, column=0, sticky="w", pady=(4 if i==0 else 0,0))
            ttk.Label(bill_frame, textvariable=var).grid(row=start_row+i, column=1, sticky="w")

        # bottom actions
        bottom = ttk.Frame(self.root, padding=8)
        bottom.pack(fill="x", padx=10)
        ttk.Button(bottom, text="Save Invoice", command=self._save_invoice).pack(side="left")
        ttk.Button(bottom, text="Show Receipt", command=self._show_receipt_window).pack(side="left", padx=8)
        ttk.Button(bottom, text="SMTP Settings", command=self._open_smtp_settings).pack(side="left", padx=8)
        ttk.Button(bottom, text="Exit", command=self.root.quit).pack(side="right")

        # status bar
        self.status_var = tk.StringVar(value="Ready")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief="sunken", anchor="w")
        status_bar.pack(fill="x", side="bottom")

    # ----- product refresh -----
    def _refresh_product_list(self):
        q = self.search_var.get().strip().lower()
        for i in self.prod_tree.get_children():
            self.prod_tree.delete(i)
        for code, p in sorted(self.products.items()):
            if not q or q in code.lower() or q in p["name"].lower():
                self.prod_tree.insert("", "end", iid=code, values=(p["code"], p["name"], f"{p['price']:.2f}", p.get("stock",0)))

    def _get_selected_product_code(self):
        sel = self.prod_tree.selection()
        if not sel:
            messagebox.showinfo("Select product", "Please select a product first.")
            return None
        return sel[0]

    def _add_to_cart_from_selection(self):
        code = self._get_selected_product_code()
        if not code:
            return
        try:
            qty = int(self.qty_var.get())
        except Exception:
            messagebox.showerror("Invalid quantity", "Enter a valid integer quantity.")
            return
        if qty <= 0:
            messagebox.showerror("Invalid quantity", "Quantity should be > 0.")
            return
        prod = self.products.get(code)
        if not prod:
            messagebox.showerror("Product error", "Selected product not found.")
            return
        if prod.get("stock",0) < qty:
            messagebox.showwarning("Stock", f"Only {prod.get('stock',0)} units available.")
            return
        if code in self.cart:
            self.cart[code]["qty"] += qty
            self.cart[code]["subtotal"] = self.cart[code]["qty"] * self.cart[code]["unit_price"]
        else:
            self.cart[code] = {
                "code": prod["code"],
                "name": prod["name"],
                "qty": qty,
                "unit_price": prod["price"],
                "subtotal": qty * prod["price"]
            }
        self._refresh_cart()
        self.status_var.set(f"Added {qty} x {prod['name']} to cart.")

    # ----- cart ops -----
    def _refresh_cart(self):
        for i in self.cart_tree.get_children():
            self.cart_tree.delete(i)
        for code, item in self.cart.items():
            self.cart_tree.insert("", "end", iid=code, values=(item["code"], item["name"], item["qty"], f"{item['unit_price']:.2f}", f"{item['subtotal']:.2f}"))
        self._refresh_totals()

    def _open_edit_cart_item(self):
        sel = self.cart_tree.selection()
        if not sel:
            messagebox.showinfo("Select item", "Select an item in the cart to edit.")
            return
        code = sel[0]
        item = self.cart[code]

        def apply_changes():
            try:
                new_qty = int(qty_var.get())
            except Exception:
                messagebox.showerror("Invalid qty", "Enter integer quantity.")
                return
            if new_qty <= 0:
                messagebox.showerror("Invalid qty", "Quantity must be > 0.")
                return
            prod = self.products.get(code)
            if prod and prod.get("stock",0) < new_qty:
                messagebox.showwarning("Stock", f"Only {prod.get('stock',0)} units available.")
                return
            item["qty"] = new_qty
            item["subtotal"] = item["unit_price"] * new_qty
            self._refresh_cart()
            edit_win.destroy()
            self.status_var.set(f"Updated {item['name']} quantity to {new_qty}.")

        edit_win = tk.Toplevel(self.root)
        edit_win.title("Edit Cart Item")
        ttk.Label(edit_win, text=f"{item['code']} - {item['name']}").pack(padx=10, pady=6)
        qty_var = tk.StringVar(value=str(item["qty"]))
        ttk.Entry(edit_win, textvariable=qty_var, width=8).pack(padx=10, pady=6)
        ttk.Button(edit_win, text="Apply", command=apply_changes).pack(pady=6)

    def _remove_selected_cart_item(self):
        sel = self.cart_tree.selection()
        if not sel:
            messagebox.showinfo("Select item", "Select an item in the cart to remove.")
            return
        code = sel[0]
        item = self.cart.pop(code, None)
        if item:
            self._refresh_cart()
            self.status_var.set(f"Removed {item['name']} from cart.")

    def _clear_cart(self):
        if not self.cart:
            return
        if not messagebox.askyesno("Clear cart", "Clear all items from the cart?"):
            return
        self.cart.clear()
        self._refresh_cart()
        self.status_var.set("Cart cleared.")

    # ----- totals & invoice -----
    def _refresh_totals(self):
        subtotal = sum(it["subtotal"] for it in self.cart.values())
        disc_pct = max(0.0, float(self.discount_pct.get()))
        discount_amt = subtotal * (disc_pct / 100.0)
        taxed_base = subtotal - discount_amt
        tax_pct = max(0.0, float(self.tax_rate.get()))
        tax_amt = taxed_base * (tax_pct / 100.0)
        grand_total = taxed_base + tax_amt

        self.subtotal_var.set(format_currency(subtotal))
        self.discount_amt_var.set(format_currency(discount_amt))
        self.tax_var.set(format_currency(tax_amt))
        self.total_var.set(format_currency(grand_total))
        return {
            "subtotal": subtotal,
            "discount_amt": discount_amt,
            "tax_amt": tax_amt,
            "grand_total": grand_total,
        }

    def _save_invoice(self):
        if not self.cart:
            messagebox.showinfo("No items", "Cart is empty — add items before saving invoice.")
            return

        email = self.email_var.get().strip()
        if not email:
            messagebox.showerror("Missing Email", "Please enter a valid customer email before saving invoice.")
            return
        if not EMAIL_RE.match(email):
            messagebox.showerror("Invalid Email", "Please enter a valid email address.")
            return

        totals = self._refresh_totals()
        inv_id = uuid.uuid4().hex[:8].upper()
        now = datetime.now()
        fname_base = f"INV_{now.strftime('%Y%m%d_%H%M%S')}_{inv_id}"
        txt_path = os.path.join(INVOICE_DIR, fname_base + ".txt")
        csv_path = os.path.join(INVOICE_DIR, fname_base + ".csv")

        # write text invoice
        lines = []
        lines.append("RETAIL SHOP")
        lines.append("Invoice ID: " + fname_base)
        lines.append("Date: " + now.strftime("%Y-%m-%d %H:%M:%S"))
        lines.append("-" * 40)
        lines.append(f"{'Code':8} {'Name':20} {'Qty':>3} {'Unit':>8} {'Total':>9}")
        for it in self.cart.values():
            lines.append(f"{it['code']:8} {it['name'][:20]:20} {it['qty']:>3} {it['unit_price']:>8.2f} {it['subtotal']:>9.2f}")
        lines.append("-" * 40)
        lines.append(f"Subtotal: {totals['subtotal']:.2f}")
        lines.append(f"Discount: {totals['discount_amt']:.2f}")
        lines.append(f"Tax: {totals['tax_amt']:.2f}")
        lines.append(f"Grand Total: {totals['grand_total']:.2f}")
        lines.append("-" * 40)
        lines.append("Thank you for shopping!")

        try:
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
        except Exception as e:
            messagebox.showerror("Save Error", f"Failed to save text invoice:\n{e}")
            return

        # write CSV invoice
        try:
            with open(csv_path, "w", newline='', encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["InvoiceID", fname_base])
                writer.writerow(["Date", now.strftime("%Y-%m-%d %H:%M:%S")])
                writer.writerow([])
                writer.writerow(["Code", "Name", "Qty", "UnitPrice", "Subtotal"])
                for it in self.cart.values():
                    writer.writerow([it["code"], it["name"], it["qty"], f"{it['unit_price']:.2f}", f"{it['subtotal']:.2f}"])
                writer.writerow([])
                writer.writerow(["Subtotal", f"{totals['subtotal']:.2f}"])
                writer.writerow(["Discount", f"{totals['discount_amt']:.2f}"])
                writer.writerow(["Tax", f"{totals['tax_amt']:.2f}"])
                writer.writerow(["GrandTotal", f"{totals['grand_total']:.2f}"])
        except Exception as e:
            messagebox.showerror("Save Error", f"Failed to save CSV invoice:\n{e}")
            return

        # reduce stock and save
        for code, it in self.cart.items():
            if code in self.products:
                self.products[code]["stock"] = max(0, self.products[code].get("stock",0) - it["qty"])
        save_products(self.products)

        # attempt to send via email (reads smtp_config if available)
        subject = f"Your Invoice {fname_base}"
        body = (
            f"Thank you for shopping!\n\n"
            f"Please find your invoice attached.\n\n"
            f"Total Amount: {totals['grand_total']:.2f}\n"
            f"Date: {now.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            "Regards,\nRetail Shop"
        )
        try:
            self._send_invoice_email(email, subject, body, attachments=[txt_path, csv_path])
        except Exception as e:
            messagebox.showwarning("Email", f"Invoice saved but email may not have been sent:\n{e}")

        # short status + popup
        self.status_var.set("Invoice saved")
        messagebox.showinfo("Saved", f"Invoice saved:\n{txt_path}\n{csv_path}")

        self.cart.clear()
        self._refresh_cart()
        self._refresh_product_list()

    def _send_invoice_email(self, recipient, subject, body, attachments=None):
        # prefer SMTP settings saved in file, otherwise fallback to constants
        cfg = load_smtp_config()
        host = cfg.get("host", "smtp.gmail.com")
        port = int(cfg.get("port", 465)) if cfg.get("port") else 465
        use_ssl = bool(cfg.get("ssl", True))
        sender = cfg.get("email", SENDER_EMAIL)
        password = cfg.get("password", SENDER_APP_PASSWORD)

        if not sender or not password:
            messagebox.showwarning("SMTP Not Configured", "SMTP settings missing. Open SMTP Settings and configure email & password/app-password.")
            return

        try:
            msg = EmailMessage()
            msg["From"] = sender
            msg["To"] = recipient
            msg["Subject"] = subject
            msg.set_content(body)

            if attachments:
                for path in attachments:
                    if os.path.exists(path):
                        with open(path, "rb") as f:
                            data = f.read()
                        filename = os.path.basename(path)
                        msg.add_attachment(data, maintype="application", subtype="octet-stream", filename=filename)

            if use_ssl:
                with smtplib.SMTP_SSL(host, port) as smtp:
                    smtp.login(sender, password)
                    smtp.send_message(msg)
            else:
                with smtplib.SMTP(host, port) as smtp:
                    smtp.ehlo()
                    smtp.starttls()
                    smtp.login(sender, password)
                    smtp.send_message(msg)

            self.status_var.set(f"Invoice sent to {recipient}")
            messagebox.showinfo("Email Sent", f"Invoice successfully sent to {recipient}.")
        except Exception as e:
            messagebox.showerror("Email Error", f"Failed to send invoice via email:\n{e}")
            self.status_var.set("Failed to send invoice email.")

    def _show_receipt_window(self):
        if not self.cart:
            messagebox.showinfo("Receipt", "Cart empty — add items first.")
            return
        totals = self._refresh_totals()
        win = tk.Toplevel(self.root)
        win.title("Receipt Preview")
        txt = tk.Text(win, width=60, height=30)
        txt.pack(fill="both", expand=True)
        now = datetime.now()
        txt.insert("end", "RETAIL SHOP\n")
        txt.insert("end", "-------------------------------\n")
        txt.insert("end", f"Date: {now.strftime('%Y-%m-%d %H:%M:%S')}\n")
        txt.insert("end", "Invoice:\n")
        txt.insert("end", f"{'Code':8} {'Name':20} {'Qty':>3} {'Unit':>8} {'Total':>9}\n")
        for it in self.cart.values():
            txt.insert("end", f"{it['code']:8} {it['name'][:20]:20} {it['qty']:>3} {it['unit_price']:>8.2f} {it['subtotal']:>9.2f}\n")
        txt.insert("end", "-------------------------------\n")
        txt.insert("end", f"Subtotal: {totals['subtotal']:.2f}\n")
        txt.insert("end", f"Discount: {totals['discount_amt']:.2f}\n")
        txt.insert("end", f"Tax: {totals['tax_amt']:.2f}\n")
        txt.insert("end", f"Grand Total: {totals['grand_total']:.2f}\n")
        txt.configure(state="disabled")

    def _open_new_product_window(self):
        def create_product():
            code = code_var.get().strip()
            name = name_var.get().strip()
            try:
                price = float(price_var.get())
                stock = int(stock_var.get())
            except Exception:
                messagebox.showerror("Invalid", "Enter valid price and stock.")
                return
            if not code or not name:
                messagebox.showerror("Missing", "Enter product code and name.")
                return
            if code in self.products:
                messagebox.showerror("Exists", "Product code already exists.")
                return
            self.products[code] = {"code": code, "name": name, "price": price, "stock": stock}
            save_products(self.products)
            self._refresh_product_list()
            new_win.destroy()
            self.status_var.set(f"Added new product: {name}")

        new_win = tk.Toplevel(self.root)
        new_win.title("Add New Product")
        code_var = tk.StringVar()
        name_var = tk.StringVar()
        price_var = tk.StringVar(value="0.0")
        stock_var = tk.StringVar(value="0")

        frm = ttk.Frame(new_win, padding=10)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Code:").grid(row=0, column=0, sticky="w")
        ttk.Entry(frm, textvariable=code_var).grid(row=0, column=1)
        ttk.Label(frm, text="Name:").grid(row=1, column=0, sticky="w")
        ttk.Entry(frm, textvariable=name_var).grid(row=1, column=1)
        ttk.Label(frm, text="Price:").grid(row=2, column=0, sticky="w")
        ttk.Entry(frm, textvariable=price_var).grid(row=2, column=1)
        ttk.Label(frm, text="Stock:").grid(row=3, column=0, sticky="w")
        ttk.Entry(frm, textvariable=stock_var).grid(row=3, column=1)
        ttk.Button(frm, text="Create", command=create_product).grid(row=4, column=0, columnspan=2, pady=8)

    def _open_smtp_settings(self):
        cfg = load_smtp_config()
        host_var = tk.StringVar(value=cfg.get("host", "smtp.gmail.com"))
        port_var = tk.IntVar(value=cfg.get("port", 465))
        use_ssl_var = tk.BooleanVar(value=cfg.get("ssl", True))
        email_var = tk.StringVar(value=cfg.get("email", ""))
        pwd_var = tk.StringVar(value=cfg.get("password", ""))

        def save_cfg():
            new = {
                "host": host_var.get().strip(),
                "port": int(port_var.get()),
                "ssl": bool(use_ssl_var.get()),
                "email": email_var.get().strip(),
                "password": pwd_var.get()
            }
            if not new["email"] or not new["password"]:
                if not messagebox.askyesno("Warning", "Email or password is empty. Save anyway?"):
                    return
            save_smtp_config(new)
            self.status_var.set("SMTP settings saved.")
            top.destroy()

        top = tk.Toplevel(self.root)
        top.title("SMTP Settings")
        frm = ttk.Frame(top, padding=12)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="SMTP Host:").grid(row=0, column=0, sticky="w")
        ttk.Entry(frm, textvariable=host_var, width=36).grid(row=0, column=1)
        ttk.Label(frm, text="Port:").grid(row=1, column=0, sticky="w")
        ttk.Entry(frm, textvariable=port_var, width=12).grid(row=1, column=1, sticky="w")
        ttk.Checkbutton(frm, text="Use SSL (465) — otherwise STARTTLS (587)", variable=use_ssl_var).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4,4))
        ttk.Label(frm, text="Sender Email:").grid(row=3, column=0, sticky="w")
        ttk.Entry(frm, textvariable=email_var, width=36).grid(row=3, column=1)
        ttk.Label(frm, text="Password / App Password:").grid(row=4, column=0, sticky="w")
        ttk.Entry(frm, textvariable=pwd_var, width=36, show="*").grid(row=4, column=1)
        ttk.Button(frm, text="Save", command=save_cfg).grid(row=5, column=0, columnspan=2, pady=8)

# ---------- entry ----------
def main():
    root = tk.Tk()
    app = BillingApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()

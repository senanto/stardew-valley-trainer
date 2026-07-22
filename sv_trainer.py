import ctypes, threading, time, tkinter as tk
from tkinter import ttk, messagebox

import pymem, pymem.pattern
from pymem.process import module_from_name

try:
    import sv_ttk
except ImportError:
    sv_ttk = None


def virtual_protect(handle, address, size, protection):
    old_protect = ctypes.c_ulong(0)
    result = ctypes.windll.kernel32.VirtualProtectEx(
        handle,
        ctypes.c_void_p(address),
        ctypes.c_size_t(size),
        ctypes.c_ulong(protection),
        ctypes.byref(old_protect),
    )
    if not result:
        raise RuntimeError("Failed to change memory protection.")
    return old_protect.value


def find_dynamic_address(pm, base_ptr, offsets):
    """Resolve a pointer chain."""
    addr = base_ptr
    for offset in offsets:
        try:
            next_addr = pm.read_ulonglong(addr)
            addr = next_addr + offset
        except Exception:
            return 0
    return addr


ITEMS_AOB_ORIGINAL = b"\x89\x56\x4C"
ITEMS_AOB_NOPPED = b"\x90\x90\x90"


def toggle_item_hack(pm, addr, enable):
    virtual_protect(pm.process_handle, addr, 3, 0x40)
    pm.write_bytes(addr, ITEMS_AOB_NOPPED if enable else ITEMS_AOB_ORIGINAL, 3)

class TrainerEngine:
    OFFSETS_GOLD = [0xC8, 0x68, 0x90, 0x28C, 0x10, 0x4C0, 0x41C]
    OFFSETS_TIME = [0x110, 0x5A0, 0x48, 0x88, 0x20, 0x308, 0x8F4]
    OFFSETS_ENERGY = [0x2E8, 0x40, 0xB0, 0xA44, 0x10, 0x478, 0x4D4]
    OFFSETS_HEALTH = [0x458, 0x40, 0x90, 0x40, 0xBF0, 0x0, 0x6EC]

    BASE_OFFSET_GOLD = 0x0049D188
    BASE_OFFSET_TIME = 0x004A9F90
    BASE_OFFSET_ENERGY = 0x0049D188
    BASE_OFFSET_HEALTH = 0x0049D188

    AOB_ITEMS = b"\x89\x56\x4C\x48\x83\xC4\x20"

    def __init__(self, log_callback):
        self.log = log_callback
        self.pm = None
        self.items_addr = 0

        self.addr_gold = 0
        self.addr_time = 0
        self.addr_energy = 0
        self.addr_health = 0

        self.freeze_gold = False
        self.freeze_energy = False
        self.freeze_time = False
        self.freeze_health = False

        self.freeze_gold_value = 99999
        self.freeze_energy_value = 999.0
        self.freeze_time_value = 600
        self.freeze_health_value = 100.0

        self._stop_event = threading.Event()
        self._thread = None

    def attach(self):
        self.pm = pymem.Pymem("Stardew Valley.exe")
        coreclr = module_from_name(self.pm.process_handle, "coreclr.dll")
        if not coreclr:
            raise RuntimeError("coreclr.dll not found.")

        self.log("Scanning memory for pointers...")

        base = coreclr.lpBaseOfDll
        self.addr_gold = find_dynamic_address(self.pm, base + self.BASE_OFFSET_GOLD, self.OFFSETS_GOLD)
        self.addr_time = find_dynamic_address(self.pm, base + self.BASE_OFFSET_TIME, self.OFFSETS_TIME)
        self.addr_energy = find_dynamic_address(self.pm, base + self.BASE_OFFSET_ENERGY, self.OFFSETS_ENERGY)
        self.addr_health = find_dynamic_address(self.pm, base + self.BASE_OFFSET_HEALTH, self.OFFSETS_HEALTH)

        self.items_addr = pymem.pattern.pattern_scan_all(self.pm.process_handle, self.AOB_ITEMS) or 0

        self.log(f"Gold address:   0x{self.addr_gold:X}" if self.addr_gold else "Gold address:   not found")
        self.log(f"Time address:   0x{self.addr_time:X}" if self.addr_time else "Time address:   not found")
        self.log(f"Energy address: 0x{self.addr_energy:X}" if self.addr_energy else "Energy address: not found")
        self.log(f"Health address: 0x{self.addr_health:X}" if self.addr_health else "Health address: not found")
        self.log(f"Items function: 0x{self.items_addr:X}" if self.items_addr else "Items function: not found")

        self._thread = threading.Thread(target=self._freeze_loop, daemon=True)
        self._thread.start()

    def detach(self):
        self._stop_event.set()
        if self.pm and self.items_addr:
            try:
                toggle_item_hack(self.pm, self.items_addr, False)
            except Exception:
                pass

    def set_gold(self, value):
        self._write_int(self.addr_gold, value, "Gold")

    def set_time(self, value):
        self._write_int(self.addr_time, value, "Time")

    def set_energy(self, value):
        self._write_float(self.addr_energy, value, "Energy")

    def set_health(self, value):
        self._write_float(self.addr_health, value, "Health")

    def _write_int(self, addr, value, label):
        if not addr:
            self.log(f"{label} address invalid, cannot write.")
            return
        self.pm.write_int(addr, int(value))
        self.log(f"{label} set to {value}.")

    def _write_float(self, addr, value, label):
        if not addr:
            self.log(f"{label} address invalid, cannot write.")
            return
        self.pm.write_float(addr, float(value))
        self.log(f"{label} set to {value}.")

    def set_items_infinite(self, enable):
        if not self.items_addr:
            self.log("Items function address not found, cannot toggle.")
            return
        toggle_item_hack(self.pm, self.items_addr, enable)
        self.log(f"Infinite items/water: {'ENABLED' if enable else 'DISABLED'}")

    def _freeze_loop(self):
        while not self._stop_event.is_set():
            try:
                if self.freeze_gold and self.addr_gold:
                    self.pm.write_int(self.addr_gold, int(self.freeze_gold_value))
                if self.freeze_energy and self.addr_energy:
                    self.pm.write_float(self.addr_energy, float(self.freeze_energy_value))
                if self.freeze_time and self.addr_time:
                    self.pm.write_int(self.addr_time, int(self.freeze_time_value))
                if self.freeze_health and self.addr_health:
                    self.pm.write_float(self.addr_health, float(self.freeze_health_value))
            except Exception:
                pass
            time.sleep(0.01)

class TrainerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Stardew Valley Trainer")
        self.geometry("560x640")
        self.minsize(520, 600)

        self.engine = TrainerEngine(self.log)

        self._build_layout()

        if sv_ttk is not None:
            sv_ttk.set_theme("dark")
        else:
            self.log("sv_ttk not installed - run: pip install sv_ttk")

    def _build_layout(self):
        outer = ttk.Frame(self, padding=16)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 12))

        ttk.Label(header, text="Stardew Valley Trainer", font=("Segoe UI", 18, "bold")).pack(side="left")
        self.status_dot = ttk.Label(header, text="\u25CF Disconnected", foreground="#e05555")
        self.status_dot.pack(side="right")

        self.connect_btn = ttk.Button(outer, text="Attach to Game", command=self.on_attach)
        self.connect_btn.pack(fill="x", pady=(0, 12))

        notebook = ttk.Notebook(outer)
        notebook.pack(fill="both", expand=True)

        self.stats_tab = ttk.Frame(notebook, padding=16)
        self.freeze_tab = ttk.Frame(notebook, padding=16)
        self.items_tab = ttk.Frame(notebook, padding=16)

        notebook.add(self.stats_tab, text="Set Values")
        notebook.add(self.freeze_tab, text="Freeze")
        notebook.add(self.items_tab, text="Items")

        self._build_stats_tab()
        self._build_freeze_tab()
        self._build_items_tab()

        log_frame = ttk.LabelFrame(outer, text="Log", padding=8)
        log_frame.pack(fill="both", expand=False, pady=(12, 0))

        self.log_box = tk.Text(log_frame, height=8, state="disabled", wrap="word",
                                bg="#1e1e1e", fg="#d4d4d4", relief="flat")
        self.log_box.pack(fill="both", expand=True)

    def _build_stats_tab(self):
        self.gold_var = tk.StringVar(value="99999")
        self.time_var = tk.StringVar(value="600")
        self.energy_var = tk.StringVar(value="999")
        self.health_var = tk.StringVar(value="100")

        self._add_value_row(self.stats_tab, "Gold", self.gold_var, self.engine.set_gold, is_int=True)
        self._add_value_row(self.stats_tab, "Time (e.g. 1300 = 1:00 PM)", self.time_var, self.engine.set_time, is_int=True)
        self._add_value_row(self.stats_tab, "Energy", self.energy_var, self.engine.set_energy, is_int=False)
        self._add_value_row(self.stats_tab, "Health", self.health_var, self.engine.set_health, is_int=False)

    def _add_value_row(self, parent, label, var, setter, is_int):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=8)
        ttk.Label(row, text=label, width=26).pack(side="left")
        ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True, padx=8)

        def apply():
            if not self._require_connection():
                return
            try:
                value = int(var.get()) if is_int else float(var.get())
            except ValueError:
                messagebox.showerror("Invalid value", "Please enter a valid number.")
                return
            setter(value)

        ttk.Button(row, text="Apply", command=apply).pack(side="right")

    def _build_freeze_tab(self):
        self.freeze_gold_var = tk.BooleanVar(value=False)
        self.freeze_energy_var = tk.BooleanVar(value=False)
        self.freeze_time_var = tk.BooleanVar(value=False)
        self.freeze_health_var = tk.BooleanVar(value=False)

        self.freeze_gold_entry = tk.StringVar(value="99999")
        self.freeze_energy_entry = tk.StringVar(value="999")
        self.freeze_time_entry = tk.StringVar(value="600")
        self.freeze_health_entry = tk.StringVar(value="100")

        self._add_freeze_row(self.freeze_tab, "Freeze Gold", self.freeze_gold_var, self.freeze_gold_entry, "gold")
        self._add_freeze_row(self.freeze_tab, "Freeze Energy", self.freeze_energy_var, self.freeze_energy_entry, "energy")
        self._add_freeze_row(self.freeze_tab, "Freeze Time", self.freeze_time_var, self.freeze_time_entry, "time")
        self._add_freeze_row(self.freeze_tab, "Freeze Health", self.freeze_health_var, self.freeze_health_entry, "health")

    def _add_freeze_row(self, parent, label, bool_var, entry_var, key):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=8)

        def on_toggle():
            if bool_var.get() and not self._require_connection():
                bool_var.set(False)
                return
            try:
                value = float(entry_var.get())
            except ValueError:
                messagebox.showerror("Invalid value", "Please enter a valid number.")
                bool_var.set(False)
                return

            setattr(self.engine, f"freeze_{key}", bool_var.get())
            setattr(self.engine, f"freeze_{key}_value", value)
            self.log(f"{label}: {'ON' if bool_var.get() else 'OFF'} (value={value})")

        ttk.Checkbutton(row, text=label, variable=bool_var, command=on_toggle).pack(side="left")
        ttk.Entry(row, textvariable=entry_var, width=12).pack(side="right")

    def _build_items_tab(self):
        ttk.Label(
            self.items_tab,
            text="Infinite items/water lets you use tools\n"
                 "(watering can, hoe, etc.) without them being consumed.",
            justify="left",
        ).pack(anchor="w", pady=(0, 16))

        btn_row = ttk.Frame(self.items_tab)
        btn_row.pack(fill="x")

        ttk.Button(
            btn_row, text="Enable Infinite Items",
            command=lambda: self._require_connection() and self.engine.set_items_infinite(True),
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))

        ttk.Button(
            btn_row, text="Disable Infinite Items",
            command=lambda: self._require_connection() and self.engine.set_items_infinite(False),
        ).pack(side="left", expand=True, fill="x", padx=(6, 0))

    def _require_connection(self):
        if self.engine.pm is None:
            messagebox.showwarning("Not connected", "Attach to the game first.")
            return False
        return True

    def on_attach(self):
        try:
            self.engine.attach()
        except Exception as exc:
            self.log(f"Error: {exc}")
            messagebox.showerror("Connection failed", str(exc))
            return
        self.status_dot.config(text="\u25CF Connected", foreground="#3fb950")
        self.connect_btn.config(text="Reconnect", command=self.on_attach)
        self.log("Connected to Stardew Valley.")

    def log(self, message):
        self.log_box.config(state="normal")
        self.log_box.insert("end", f"{message}\n")
        self.log_box.see("end")
        self.log_box.config(state="disabled")

    def on_close(self):
        self.engine.detach()
        self.destroy()


if __name__ == "__main__":
    app = TrainerApp()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    app.mainloop()

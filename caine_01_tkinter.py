#!/usr/bin/env python3
"""
Caine-01
---------
API kullanmadan, tamamen yerel çalışan (offline) Tkinter tabanlı sohbet uygulaması.
- Sohbetler SQLite veritabanına kaydedilir.
- Geçmiş sohbetler listelenir ve yeniden açılabilir.
- Sohbet silme yoktur (kalıcı kayıt).
- Motor, yerel kural tabanlı + hafıza destekli bir yanıtlayıcıdır.

Not: Bu bir LLM değildir; API kullanmadan yerel çalıştığı için “çok akıllı” görünmesi
amaçlı birden fazla strateji birleştirilmiştir.
"""

from __future__ import annotations

import ast
import datetime as dt
import difflib
import json
import os
import random
import re
import sqlite3
import textwrap
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk
from typing import Iterable, Optional

APP_NAME = "caine-01"
DB_FILE = "caine_01_memory.db"
CONFIG_FILE = "caine_01_config.json"
KNOWLEDGE_DIR = "knowledge"


# -----------------------------
# Veri katmanı
# -----------------------------
class MemoryStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self) -> None:
        cur = self.conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id)
            )
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_conv_id ON messages(conversation_id)"
        )
        self.conn.commit()

    def create_conversation(self, title: str) -> int:
        now = dt.datetime.now().isoformat(timespec="seconds")
        cur = self.conn.cursor()
        cur.execute(
            "INSERT INTO conversations (title, created_at, updated_at) VALUES (?, ?, ?)",
            (title, now, now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def list_conversations(self) -> list[sqlite3.Row]:
        cur = self.conn.cursor()
        cur.execute(
            "SELECT id, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC"
        )
        return list(cur.fetchall())

    def get_messages(self, conversation_id: int) -> list[sqlite3.Row]:
        cur = self.conn.cursor()
        cur.execute(
            """
            SELECT id, role, content, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id ASC
            """,
            (conversation_id,),
        )
        return list(cur.fetchall())

    def append_message(self, conversation_id: int, role: str, content: str) -> None:
        now = dt.datetime.now().isoformat(timespec="seconds")
        cur = self.conn.cursor()
        cur.execute(
            """
            INSERT INTO messages (conversation_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (conversation_id, role, content, now),
        )
        cur.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (now, conversation_id),
        )
        self.conn.commit()

    def fetch_recent_user_messages(self, limit: int = 200) -> list[str]:
        cur = self.conn.cursor()
        cur.execute(
            """
            SELECT content
            FROM messages
            WHERE role = 'user'
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        )
        return [row["content"] for row in cur.fetchall()]

    def close(self) -> None:
        self.conn.close()


# -----------------------------
# Basit güvenli hesaplama
# -----------------------------
class SafeCalculator:
    ALLOWED_BINOPS = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
        ast.FloorDiv: lambda a, b: a // b,
        ast.Mod: lambda a, b: a % b,
        ast.Pow: lambda a, b: a**b,
    }

    ALLOWED_UNARY = {ast.UAdd: lambda a: +a, ast.USub: lambda a: -a}

    @classmethod
    def evaluate(cls, expression: str) -> float:
        node = ast.parse(expression, mode="eval")
        return cls._eval_node(node.body)

    @classmethod
    def _eval_node(cls, node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value

        if isinstance(node, ast.UnaryOp) and type(node.op) in cls.ALLOWED_UNARY:
            return cls.ALLOWED_UNARY[type(node.op)](cls._eval_node(node.operand))

        if isinstance(node, ast.BinOp) and type(node.op) in cls.ALLOWED_BINOPS:
            left = cls._eval_node(node.left)
            right = cls._eval_node(node.right)
            return cls.ALLOWED_BINOPS[type(node.op)](left, right)

        raise ValueError("Desteklenmeyen ifade")


@dataclass
class KnowledgeSnippet:
    source: str
    content: str


# -----------------------------
# API'siz yanıt motoru
# -----------------------------
class CaineBrain:
    def __init__(self, store: MemoryStore, knowledge_path: Path):
        self.store = store
        self.knowledge_path = knowledge_path
        self.identity = (
            "Ben Caine-01. Dijital bir sirkin sunucusu gibi davranan, "
            "yerel hafızalı bir yardımcıyım."
        )
        self.system_style = (
            "Meraklı, yaratıcı, hafif teatral ve net bir anlatım kullan. "
            "Türkçe cevap ver."
        )

    def respond(self, user_text: str, current_messages: list[sqlite3.Row]) -> str:
        cleaned = user_text.strip()
        lowered = cleaned.lower()

        # 1) Kimlik / sürüm soruları
        if any(k in lowered for k in ["adın", "ismin", "sürüm", "version"]):
            return (
                "Benim adım Caine, sürümüm **caine-01**. "
                "Bu sürüm tamamen yerel çalışır ve sohbet hafızasını kalıcı tutar."
            )

        # 2) Saat / tarih
        if "saat" in lowered or "tarih" in lowered:
            now = dt.datetime.now()
            return (
                f"Yerel zamana göre şu an: {now:%d.%m.%Y %H:%M:%S}. "
                "İstersen planını bu saate göre birlikte düzenleyebiliriz."
            )

        # 3) Hesaplama
        calc_match = re.search(r"(?:hesapla|calc|compute)\s*[:\-]?\s*(.+)", lowered)
        if calc_match:
            expr = calc_match.group(1)
            try:
                result = SafeCalculator.evaluate(expr)
                return f"Hesap sonucu: **{result}**"
            except Exception:
                return "Bu ifadeyi güvenli şekilde hesaplayamadım. Örnek: `hesapla 12*(4+3)`"

        # 4) Geçmişten benzer mesaj bulma
        memory_hit = self._find_similar_past_message(cleaned)

        # 5) Yerel bilgi dosyalarından eşleşme
        knowledge_hit = self._search_knowledge(cleaned)

        # 6) Konuşma bağlamından mini özet
        context_summary = self._summarize_context(current_messages)

        # 7) Genel yanıt üretimi
        return self._compose_answer(
            query=cleaned,
            memory_hit=memory_hit,
            knowledge_hit=knowledge_hit,
            context_summary=context_summary,
        )

    def _find_similar_past_message(self, query: str) -> Optional[str]:
        history = self.store.fetch_recent_user_messages(limit=300)
        if not history:
            return None

        scored: list[tuple[float, str]] = []
        for msg in history:
            ratio = difflib.SequenceMatcher(None, query.lower(), msg.lower()).ratio()
            if ratio > 0.55:
                scored.append((ratio, msg))

        if not scored:
            return None

        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1]

    def _knowledge_files(self) -> Iterable[Path]:
        if not self.knowledge_path.exists():
            return []
        return sorted(self.knowledge_path.glob("*.txt"))

    def _search_knowledge(self, query: str) -> Optional[KnowledgeSnippet]:
        terms = [t for t in re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9]+", query.lower()) if len(t) > 2]
        if not terms:
            return None

        best_score = 0
        best: Optional[KnowledgeSnippet] = None

        for file_path in self._knowledge_files():
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            lower_text = text.lower()
            score = sum(lower_text.count(term) for term in terms)
            if score > best_score:
                snippet = self._best_snippet(text, terms)
                best_score = score
                best = KnowledgeSnippet(source=file_path.name, content=snippet)

        return best

    def _best_snippet(self, text: str, terms: list[str], window: int = 380) -> str:
        lower_text = text.lower()
        positions = [lower_text.find(term) for term in terms if lower_text.find(term) >= 0]
        if not positions:
            return textwrap.shorten(text.strip(), width=window, placeholder=" ...")

        pos = min(positions)
        start = max(0, pos - window // 3)
        end = min(len(text), start + window)
        snippet = text[start:end].strip().replace("\n", " ")
        return textwrap.shorten(snippet, width=window, placeholder=" ...")

    def _summarize_context(self, current_messages: list[sqlite3.Row], max_turns: int = 6) -> str:
        if not current_messages:
            return "Henüz bu konuşmada mesaj yok."

        recent = current_messages[-max_turns:]
        compact = []
        for msg in recent:
            role = "Sen" if msg["role"] == "user" else "Caine"
            text = msg["content"].replace("\n", " ").strip()
            compact.append(f"{role}: {text[:70]}")

        return " | ".join(compact)

    def _compose_answer(
        self,
        query: str,
        memory_hit: Optional[str],
        knowledge_hit: Optional[KnowledgeSnippet],
        context_summary: str,
    ) -> str:
        openers = [
            "Harika bir soru! Dijital çadırın ışıklarını açıyorum.",
            "Sahne hazır. Caine-01 analizi başlatıyor.",
            "Muhteşem! Bu konuyu birlikte parçalayalım.",
        ]
        opener = random.choice(openers)

        sections = [opener]
        sections.append(f"\n**Soru Algısı:** `{query}`")

        if knowledge_hit:
            sections.append(
                f"\n**Yerel Bilgi Bankası ({knowledge_hit.source})**\n"
                f"{knowledge_hit.content}"
            )

        if memory_hit and memory_hit.lower() != query.lower():
            sections.append(
                "\n**Geçmiş Hafıza Eşleşmesi**\n"
                f"Daha önce buna benzer bir şey söylemiştin: “{memory_hit}”"
            )

        sections.append(
            "\n**Bağlam Özeti**\n"
            f"{context_summary}"
        )

        guide = (
            "\n**Önerim**\n"
            "1) Hedefini 1 cümlede netleştir.\n"
            "2) Kısıtlarını yaz (zaman, araç, seviye).\n"
            "3) İstersen sana adım adım uygulama planı çıkarayım."
        )
        sections.append(guide)

        return "\n".join(sections)


# -----------------------------
# Tkinter UI
# -----------------------------
class CaineApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Caine-01 | Offline AI Circus")
        self.geometry("1200x760")
        self.minsize(980, 650)

        self.base_dir = Path(__file__).resolve().parent
        self.db_path = self.base_dir / DB_FILE
        self.config_path = self.base_dir / CONFIG_FILE
        self.knowledge_path = self.base_dir / KNOWLEDGE_DIR
        self.knowledge_path.mkdir(exist_ok=True)

        self.store = MemoryStore(self.db_path)
        self.brain = CaineBrain(self.store, self.knowledge_path)

        self.current_conversation_id: Optional[int] = None

        self._setup_styles()
        self._build_layout()
        self._load_config()
        self._refresh_conversation_list()

        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure("Sidebar.TFrame", background="#1f2937")
        style.configure("Main.TFrame", background="#111827")
        style.configure("Title.TLabel", background="#1f2937", foreground="#f9fafb", font=("Segoe UI", 12, "bold"))
        style.configure("Info.TLabel", background="#1f2937", foreground="#93c5fd", font=("Segoe UI", 9))

    def _build_layout(self) -> None:
        root = ttk.Frame(self)
        root.pack(fill="both", expand=True)

        # Sol panel
        left = ttk.Frame(root, style="Sidebar.TFrame", width=290)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        ttk.Label(left, text="🎪 Caine-01", style="Title.TLabel").pack(anchor="w", padx=12, pady=(12, 4))
        ttk.Label(left, text="Kalıcı Sohbet Hafızası", style="Info.TLabel").pack(anchor="w", padx=12, pady=(0, 8))

        btn_wrap = tk.Frame(left, bg="#1f2937")
        btn_wrap.pack(fill="x", padx=12, pady=8)

        self.new_btn = tk.Button(
            btn_wrap,
            text="+ Yeni Sohbet",
            bg="#2563eb",
            fg="white",
            relief="flat",
            command=self.new_conversation,
        )
        self.new_btn.pack(fill="x")

        self.conv_listbox = tk.Listbox(
            left,
            bg="#111827",
            fg="#e5e7eb",
            selectbackground="#374151",
            selectforeground="#ffffff",
            relief="flat",
            activestyle="none",
            font=("Segoe UI", 10),
        )
        self.conv_listbox.pack(fill="both", expand=True, padx=12, pady=(8, 12))
        self.conv_listbox.bind("<<ListboxSelect>>", self.on_select_conversation)

        info = tk.Label(
            left,
            text="Not: Bu sürümde sohbetler silinmez.\nVeri kalıcı olarak saklanır.",
            justify="left",
            bg="#1f2937",
            fg="#9ca3af",
            font=("Segoe UI", 9),
        )
        info.pack(anchor="w", padx=12, pady=(0, 12))

        # Sağ panel
        right = ttk.Frame(root, style="Main.TFrame")
        right.pack(side="left", fill="both", expand=True)

        top_bar = tk.Frame(right, bg="#111827")
        top_bar.pack(fill="x", padx=14, pady=(12, 4))

        self.header_label = tk.Label(
            top_bar,
            text="Sohbet seç veya yeni sohbet aç",
            bg="#111827",
            fg="#f9fafb",
            font=("Segoe UI", 13, "bold"),
        )
        self.header_label.pack(side="left")

        self.chat_area = scrolledtext.ScrolledText(
            right,
            wrap="word",
            bg="#0f172a",
            fg="#e2e8f0",
            insertbackground="#e2e8f0",
            font=("Consolas", 11),
            relief="flat",
            padx=12,
            pady=12,
        )
        self.chat_area.pack(fill="both", expand=True, padx=14, pady=(4, 10))
        self.chat_area.configure(state="disabled")

        input_wrap = tk.Frame(right, bg="#111827")
        input_wrap.pack(fill="x", padx=14, pady=(0, 14))

        self.entry = tk.Text(
            input_wrap,
            height=4,
            bg="#1e293b",
            fg="#f8fafc",
            insertbackground="#f8fafc",
            relief="flat",
            font=("Segoe UI", 10),
        )
        self.entry.pack(side="left", fill="both", expand=True)
        self.entry.bind("<Return>", self.on_enter_send)
        self.entry.bind("<Shift-Return>", self.on_shift_enter_newline)

        send_btn = tk.Button(
            input_wrap,
            text="Gönder",
            command=self.send_message,
            bg="#10b981",
            fg="white",
            relief="flat",
            width=12,
            height=3,
        )
        send_btn.pack(side="left", padx=(8, 0))

    def _load_config(self) -> None:
        if not self.config_path.exists():
            return
        try:
            config = json.loads(self.config_path.read_text(encoding="utf-8"))
            last_id = config.get("last_conversation_id")
            if isinstance(last_id, int):
                self.current_conversation_id = last_id
        except Exception:
            pass

    def _save_config(self) -> None:
        data = {"last_conversation_id": self.current_conversation_id}
        self.config_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _refresh_conversation_list(self) -> None:
        self.conversations = self.store.list_conversations()
        self.conv_listbox.delete(0, tk.END)

        for row in self.conversations:
            ts = row["updated_at"].replace("T", " ")
            self.conv_listbox.insert(tk.END, f"#{row['id']} • {row['title']}  ({ts})")

        if self.current_conversation_id:
            for idx, row in enumerate(self.conversations):
                if row["id"] == self.current_conversation_id:
                    self.conv_listbox.select_set(idx)
                    self.conv_listbox.see(idx)
                    self.load_conversation(row["id"])
                    break

    def new_conversation(self) -> None:
        title = f"Yeni Sohbet {dt.datetime.now():%d-%m-%Y %H:%M}"
        conv_id = self.store.create_conversation(title)
        self.current_conversation_id = conv_id
        self._save_config()
        self._refresh_conversation_list()
        self._write_system_welcome()

    def _write_system_welcome(self) -> None:
        welcome = (
            "Hoş geldin! Ben Caine-01.\n"
            "- API kullanmadan yerel çalışıyorum.\n"
            "- Sohbet geçmişini kalıcı saklıyorum.\n"
            "- Eski sohbetlerini soldan tekrar açabilirsin.\n\n"
            "Hazırsan bir hedef yaz ve sahneyi başlatalım."
        )
        if self.current_conversation_id is not None:
            self.store.append_message(self.current_conversation_id, "assistant", welcome)
        self.load_conversation(self.current_conversation_id)

    def on_select_conversation(self, _event=None) -> None:
        selection = self.conv_listbox.curselection()
        if not selection:
            return
        row = self.conversations[selection[0]]
        self.current_conversation_id = int(row["id"])
        self._save_config()
        self.load_conversation(self.current_conversation_id)

    def load_conversation(self, conv_id: Optional[int]) -> None:
        if conv_id is None:
            return
        messages = self.store.get_messages(conv_id)

        title = next((r["title"] for r in self.conversations if r["id"] == conv_id), f"Sohbet #{conv_id}")
        self.header_label.config(text=f"{title}  |  ID: {conv_id}")

        self.chat_area.configure(state="normal")
        self.chat_area.delete("1.0", tk.END)
        for msg in messages:
            who = "Sen" if msg["role"] == "user" else "Caine"
            self.chat_area.insert(tk.END, f"[{msg['created_at'].replace('T', ' ')}] {who}:\n")
            self.chat_area.insert(tk.END, f"{msg['content']}\n\n")
        self.chat_area.configure(state="disabled")
        self.chat_area.see(tk.END)

    def append_to_chat_area(self, role: str, content: str) -> None:
        ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        who = "Sen" if role == "user" else "Caine"
        self.chat_area.configure(state="normal")
        self.chat_area.insert(tk.END, f"[{ts}] {who}:\n{content}\n\n")
        self.chat_area.configure(state="disabled")
        self.chat_area.see(tk.END)

    def on_shift_enter_newline(self, _event):
        return None

    def on_enter_send(self, event):
        self.send_message()
        return "break"

    def send_message(self) -> None:
        if self.current_conversation_id is None:
            self.new_conversation()

        user_text = self.entry.get("1.0", tk.END).strip()
        if not user_text:
            return

        self.entry.delete("1.0", tk.END)
        conv_id = int(self.current_conversation_id)

        self.store.append_message(conv_id, "user", user_text)
        self.append_to_chat_area("user", user_text)

        current_messages = self.store.get_messages(conv_id)
        ai_reply = self.brain.respond(user_text, current_messages)

        self.store.append_message(conv_id, "assistant", ai_reply)
        self.append_to_chat_area("assistant", ai_reply)

        self._refresh_conversation_list()

    def on_close(self) -> None:
        self._save_config()
        self.store.close()
        self.destroy()


def ensure_seed_knowledge(base_dir: Path) -> None:
    knowledge_dir = base_dir / KNOWLEDGE_DIR
    knowledge_dir.mkdir(exist_ok=True)

    starter_file = knowledge_dir / "caine_world.txt"
    if starter_file.exists():
        return

    starter_file.write_text(
        textwrap.dedent(
            """
            Caine-01 Bilgi Notları
            ----------------------
            - Bu sistem API kullanmadan yerelde çalışır.
            - Sohbet geçmişi SQLite veritabanına yazılır.
            - Geçmiş sohbetler yeniden açılarak kaldığı yerden devam edilebilir.
            - Kullanıcı hedef belirtirse, Caine-01 adım adım plan üretir.
            - 'hesapla 2+2' gibi komutlarla güvenli aritmetik yapabilir.
            """
        ).strip(),
        encoding="utf-8",
    )


def main() -> None:
    base = Path(__file__).resolve().parent
    ensure_seed_knowledge(base)

    app = CaineApp()
    app.mainloop()


if __name__ == "__main__":
    main()

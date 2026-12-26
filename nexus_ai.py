import json
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText

import pyautogui
import speech_recognition as sr
from openai import OpenAI

APP_TITLE = "NEXUS AI | Roblox Edition"

SYSTEM_PROMPT = """
Translate Korean or English user commands into a small, safe set of Roblox
keyboard/mouse actions. Return JSON only:
{"say":"짧은 한국어 안내","actions":[{"action":"forward","seconds":1.0}]}

Allowed actions: forward, backward, left, right, jump, interact, inventory,
click, stop.
Keys: forward=w, backward=s, left=a, right=d, jump=space,
interact=e, inventory=tab. click means one left click at the current pointer.
stop releases keys and ends the sequence.
Each action duration must be between 0.1 and 3.0 seconds. Never output code,
shell commands, arbitrary key names, arbitrary coordinates, or more than
6 actions. Never claim to see the game or know its state. Do not attempt
exploits, bypasses, purchases, chat messages, or account actions.
For unclear or unsupported requests, return an empty actions array and a
brief Korean explanation.
"""

KEYS = {
    "forward": "w",
    "backward": "s",
    "left": "a",
    "right": "d",
    "jump": "space",
    "interact": "e",
    "inventory": "tab",
}


class NexusApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("760x700")
        self.root.minsize(650, 600)
        self.root.configure(bg="#0b1020")

        self.client = None
        self.busy = False
        self.stop_event = threading.Event()
        self.listening = False
        self.recognizer = sr.Recognizer()

        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.03

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TButton", font=("Segoe UI", 10), padding=8)

        header = tk.Frame(self.root, bg="#101a33", padx=22, pady=18)
        header.pack(fill="x")
        tk.Label(
            header, text="NEXUS AI", bg="#101a33", fg="#f4f7ff",
            font=("Segoe UI", 25, "bold")
        ).pack(anchor="w")
        tk.Label(
            header, text="ROBLOX COMMAND ASSISTANT  •  WINDOWS",
            bg="#101a33", fg="#8da6d8", font=("Segoe UI", 9, "bold")
        ).pack(anchor="w")

        body = tk.Frame(self.root, bg="#0b1020", padx=22, pady=16)
        body.pack(fill="both", expand=True)

        tk.Label(
            body, text="1. OpenAI API 연결", bg="#0b1020", fg="#dce5ff",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor="w")

        api_row = tk.Frame(body, bg="#0b1020")
        api_row.pack(fill="x", pady=(7, 14))
        self.api_entry = tk.Entry(
            api_row, show="•", bg="#151d33", fg="white",
            insertbackground="white", relief="flat", font=("Segoe UI", 10)
        )
        self.api_entry.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 8))
        ttk.Button(api_row, text="연결 확인", command=self.connect_ai).pack(side="left")

        tk.Label(
            body, text="2. 명령 입력", bg="#0b1020", fg="#dce5ff",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor="w")
        self.command_entry = tk.Entry(
            body, bg="#151d33", fg="white", insertbackground="white",
            relief="flat", font=("Segoe UI", 12)
        )
        self.command_entry.pack(fill="x", pady=(7, 8), ipady=11)
        self.command_entry.bind("<Return>", lambda _event: self.send_command())

        controls = tk.Frame(body, bg="#0b1020")
        controls.pack(fill="x", pady=(0, 14))
        ttk.Button(controls, text="명령 실행", command=self.send_command).pack(side="left", padx=(0, 8))
        self.listen_btn = ttk.Button(
            controls, text="🎙 음성 명령 듣기", command=self.listen_once
        )
        self.listen_btn.pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="■ 즉시 중지", command=self.stop_now).pack(side="left")

        tk.Label(
            body, text="3. 실행 상태", bg="#0b1020", fg="#dce5ff",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor="w")
        self.status = tk.Label(
            body, text="AI 연결 전 · Roblox를 실행한 뒤 게임 창을 선택하세요.",
            bg="#121c32", fg="#a9c5ff", anchor="w", padx=12, pady=11,
            font=("Segoe UI", 9)
        )
        self.status.pack(fill="x", pady=(7, 10))

        tk.Label(
            body, text="활동 기록", bg="#0b1020", fg="#dce5ff",
            font=("Segoe UI", 11, "bold")
        ).pack(anchor="w")
        self.log = ScrolledText(
            body, height=13, bg="#080d19", fg="#c9d6f2",
            insertbackground="white", relief="flat",
            font=("Consolas", 9), wrap="word"
        )
        self.log.pack(fill="both", expand=True, pady=(7, 10))
        self.log.configure(state="disabled")

        tk.Label(
            body,
            text="안전 안내: 명령은 허용된 기본 조작만 실행합니다. 게임별 규칙을 확인하고, 자동화가 금지된 게임에서는 사용하지 마세요. 마우스를 화면 왼쪽 위 모서리로 옮기면 PyAutoGUI 안전장치가 동작합니다.",
            bg="#0b1020", fg="#7f91b4", wraplength=700,
            font=("Segoe UI", 8)
        ).pack(anchor="w")

    def log_msg(self, message):
        def add():
            self.log.configure(state="normal")
            self.log.insert("end", f"• {message}\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        self.root.after(0, add)

    def set_status(self, message):
        self.root.after(0, lambda: self.status.config(text=message))

    def connect_ai(self):
        key = self.api_entry.get().strip()
        if not key:
            messagebox.showwarning("API 키 필요", "OpenAI API 키를 입력해 주세요.")
            return
        try:
            client = OpenAI(api_key=key)
            client.models.list()
            self.client = client
            self.set_status("AI 연결 성공 · 명령을 입력하거나 음성 버튼을 누르세요.")
            self.log_msg("OpenAI 연결 성공")
        except Exception as exc:
            self.client = None
            messagebox.showerror("연결 실패", f"API 연결을 확인하지 못했어요.\n{exc}")

    def send_command(self):
        command = self.command_entry.get().strip()
        if not command:
            return
        if not self.client:
            messagebox.showinfo(
                "AI 연결", "먼저 OpenAI API 키를 입력하고 연결 확인을 눌러 주세요."
            )
            return
        if self.busy:
            self.log_msg("현재 명령 실행 중입니다. 중지 후 다시 시도하세요.")
            return

        self.command_entry.delete(0, "end")
        self.stop_event.clear()
        self.busy = True
        self.set_status("AI가 명령을 해석하고 있어요…")
        threading.Thread(
            target=self._interpret_and_run, args=(command,), daemon=True
        ).start()

    def _interpret_and_run(self, command):
        try:
            response = self.client.chat.completions.create(
                model="gpt-4o-mini",
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": command},
                ],
            )
            data = json.loads(response.choices[0].message.content)
            say = str(data.get("say", "명령을 처리할게요."))[:180]
            actions = data.get("actions", [])
            if not isinstance(actions, list) or len(actions) > 6:
                raise ValueError("잘못된 AI 응답")

            self.log_msg(f"사용자: {command}")
            self.log_msg(f"NEXUS: {say}")
            self.set_status(say)
            self._execute_actions(actions)
        except pyautogui.FailSafeException:
            self.stop_event.set()
            self.log_msg("PyAutoGUI 안전장치 작동: 마우스가 왼쪽 위 모서리에 있습니다.")
            self.set_status("안전장치 작동 · 입력을 중지했습니다.")
        except Exception as exc:
            self.log_msg(f"오류: {exc}")
            self.set_status("오류가 발생했어요. API 연결과 인터넷을 확인하세요.")
        finally:
            self._release_all()
            self.busy = False

    def _execute_actions(self, actions):
        for item in actions:
            if self.stop_event.is_set():
                break
            if not isinstance(item, dict):
                continue

            action = item.get("action")
            if action == "stop":
                self.stop_event.set()
                self._release_all()
                self.log_msg("중지 명령 실행")
                break

            try:
                seconds = max(0.1, min(float(item.get("seconds", 0.5)), 3.0))
            except (TypeError, ValueError):
                seconds = 0.5

            if action in KEYS:
                key = KEYS[action]
                pyautogui.keyDown(key)
                self.log_msg(f"키 입력: {action} ({seconds:.1f}초)")
                end_time = time.time() + seconds
                while time.time() < end_time and not self.stop_event.is_set():
                    time.sleep(0.04)
                pyautogui.keyUp(key)
            elif action == "click":
                pyautogui.click()
                self.log_msg("마우스 왼쪽 클릭 (현재 포인터 위치)")
            else:
                self.log_msg(f"지원하지 않는 동작 무시: {action}")

    def _release_all(self):
        for key in KEYS.values():
            try:
                pyautogui.keyUp(key)
            except Exception:
                pass

    def stop_now(self):
        self.stop_event.set()
        self._release_all()
        self.set_status("중지 요청 · 모든 NEXUS 키 입력을 해제했습니다.")
        self.log_msg("사용자가 즉시 중지를 눌렀습니다.")

    def listen_once(self):
        if self.listening:
            return
        self.listening = True
        self.listen_btn.configure(text="🎙 듣는 중…")
        self.set_status("마이크에 한국어 명령을 말해 주세요.")
        threading.Thread(target=self._listen_worker, daemon=True).start()

    def _listen_worker(self):
        try:
            with sr.Microphone() as source:
                self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
                audio = self.recognizer.listen(
                    source, timeout=5, phrase_time_limit=7
                )
            spoken = self.recognizer.recognize_google(audio, language="ko-KR")
            self.root.after(0, lambda: self.command_entry.delete(0, "end"))
            self.root.after(0, lambda: self.command_entry.insert(0, spoken))
            self.log_msg(f"음성 인식: {spoken}")
            self.root.after(0, self.send_command)
        except sr.WaitTimeoutError:
            self.set_status("음성이 감지되지 않았어요. 다시 눌러 주세요.")
        except sr.UnknownValueError:
            self.set_status("음성을 이해하지 못했어요. 다시 말해 주세요.")
        except Exception as exc:
            self.set_status(f"마이크 오류: {exc}")
            self.log_msg(f"마이크 오류: {exc}")
        finally:
            self.listening = False
            self.root.after(
                0, lambda: self.listen_btn.configure(text="🎙 음성 명령 듣기")
            )

    def on_close(self):
        self.stop_event.set()
        self._release_all()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = NexusApp(root)
    root.mainloop()

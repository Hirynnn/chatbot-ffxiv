"""Interface de linha de comando (CLI) interativa para o chatbot FFXIV AI.

Uso:
    python -m src.main
    python -m src.main --expansion SHB --question "Who is Emet-Selch?"
"""

from __future__ import annotations

import argparse
import sys

from src.chatbot.gemini import GeminiConfigError
from src.chatbot.rag import FFXIVRAG, RAGResponse
from src.config import get_settings
from src.models import Expansion


def _print_response(resp: RAGResponse) -> None:
    if resp.spoiler_warning:
        print(f"\n[!] {resp.spoiler_warning}")
    print(f"\nFFXIV AI:\n{resp.answer}")
    if resp.sources:
        print("\nFontes consultadas:")
        for ref in resp.sources:
            url_part = f" -> {ref.source_url}" if ref.source_url else ""
            print(f"  - [{ref.source_type}] {ref.title} ({ref.expansion} | {ref.source_id}){url_part}")
    print()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chatbot FFXIV AI (RAG + Controle de Spoilers)")
    parser.add_argument(
        "--expansion",
        type=str,
        default=None,
        help="Expansão máxima permitida (ARR, HW, SB, SHB, EW, DT)",
    )
    parser.add_argument("--question", type=str, default=None, help="Pergunta única (modo não interativo)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    current_exp = (
        Expansion.from_value(args.expansion) if args.expansion else settings.default_max_expansion
    )

    rag = FFXIVRAG()

    if args.question:
        try:
            resp = rag.ask(args.question, max_expansion=current_exp)
            _print_response(resp)
        except GeminiConfigError as exc:
            print(f"Erro de configuração: {exc}", file=sys.stderr)
            sys.exit(1)
        return

    print("=== FFXIV AI — Assistente Especializado em Final Fantasy XIV ===")
    print(f"Expansão atual (sem spoilers posteriores): {current_exp.full_name} ({current_exp.value})")
    print("Comandos: /expansion <ARR|HW|SB|SHB|EW|DT> | /sair\n")

    while True:
        try:
            user_input = input("Você: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAté logo, Warrior of Light!")
            break

        if not user_input:
            continue

        if user_input.lower() in {"/sair", "/exit", "/quit"}:
            print("Até logo, Warrior of Light!")
            break

        if user_input.lower().startswith("/expansion"):
            parts = user_input.split(maxsplit=1)
            if len(parts) < 2:
                print("Uso: /expansion ARR|HW|SB|SHB|EW|DT\n")
                continue
            try:
                current_exp = Expansion.from_value(parts[1])
                print(f"Limite atualizado para: {current_exp.full_name} ({current_exp.value})\n")
            except ValueError as exc:
                print(f"{exc}\n")
            continue

        try:
            resp = rag.ask(user_input, max_expansion=current_exp)
            _print_response(resp)
        except GeminiConfigError as exc:
            print(f"\nErro de configuração: {exc}\n")
        except Exception as exc:
            print(f"\nErro ao processar pergunta: {exc}\n")


if __name__ == "__main__":
    main()

"""Expliziter Live-Test. Aufruf mit python -m tests.live_web_chat --live."""

import argparse
import logging
import os
import re
from collections import Counter
from contextlib import ExitStack
from urllib.parse import urlsplit
from unittest.mock import patch


CASES = (2, 3, 4, 5, 6, 10, 13)
LIMIT = {"tavily": 15, "text": 35, "embedding": 40}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--cases", nargs="+", type=int, choices=CASES, default=CASES)
    parser.add_argument("--text-budget", type=int, default=LIMIT["text"], choices=range(1, LIMIT["text"] + 1),
                        metavar="ANZAHL")
    parser.add_argument("--tavily-budget", type=int, default=LIMIT["tavily"], choices=range(1, LIMIT["tavily"] + 1),
                        metavar="ANZAHL")
    parser.add_argument("--seed-follow-up", action="store_true",
                        help="Das bereits beobachtete PDF-only-Chatpaar für Fall 10 synthetisch anlegen.")
    args = parser.parse_args()
    if len(args.cases) != len(set(args.cases)):
        parser.error("Jeden Fall höchstens einmal auswählen.")

    from dotenv import load_dotenv

    load_dotenv()
    if not all(os.getenv(key) for key in ("GEMINI_API_KEY", "TAVILY_API_KEY", "JWT_SECRET_KEY")):
        print("Live-Test nicht gestartet. Erforderliche lokale Konfiguration fehlt.")
        return 2

    import requests
    from google.genai import _api_client
    from app.services import retrieval_service
    from tests.web_chat_fixture import create_chat, isolated_chat, seed_follow_up, send

    logging.basicConfig(level=logging.WARNING)
    logger = logging.getLogger("uvicorn.error.studyai.web")
    logger.setLevel(logging.DEBUG)
    attempts = Counter()
    received = Counter()
    original_gemini = _api_client.BaseApiClient._request_once
    original_tavily = requests.Session.send

    budget = {**LIMIT, "text": args.text_budget, "tavily": args.tavily_budget}

    def consume(channel):
        if attempts[channel] >= budget[channel]:
            raise RuntimeError("Live-Testbudget erreicht")
        attempts[channel] += 1

    def gemini_request(client, http_request, *args, **kwargs):
        # Auf SDK-Transportebene zählt auch ein Retry als Versuch.
        channel = "embedding" if "embedContent" in http_request.url else "text"
        consume(channel)
        try:
            response = original_gemini(client, http_request, *args, **kwargs)
        except Exception as error:
            code = getattr(error, "code", None)
            if isinstance(code, int):
                received[channel] += 1
            print(f"{channel} Versuch {attempts[channel]}: {type(error).__name__} status={code if isinstance(code, int) else 'transport'}")
            raise
        received[channel] += 1
        return response

    def tavily_request(client, request, **kwargs):
        # Zählt auch einen eventuellen weiteren Versand durch requests.
        consume("tavily")
        response = original_tavily(client, request, **kwargs)
        received["tavily"] += 1
        print(f"Tavily HTTP {response.status_code}")
        return response

    # Alle fünf synthetischen Chunks passen in top_k. Der Test braucht daher
    # keine externen Embeddings für die Rangfolge. Embedding und SQL-Filter
    # werden in den Backendtests separat geprüft.
    results = {}
    with ExitStack() as stack:
        stack.enter_context(patch.object(_api_client.BaseApiClient, "_request_once", gemini_request))
        stack.enter_context(patch.object(requests.Session, "send", tavily_request))
        stack.enter_context(patch.object(retrieval_service, "create_embedding", return_value=[0.1] * 768))
        http = stack.enter_context(isolated_chat())
        for case in args.cases:
            chat = create_chat(http)
            before = attempts.copy()
            print(f"\nFall {case}", flush=True)
            if case == 10 and args.seed_follow_up:
                seed_follow_up(http, chat)
            elif case == 10:
                context = send(http, chat, 9)
                if context.status_code != 201:
                    print(f"Vorbereitende Chatnachricht HTTP {context.status_code}", flush=True)
                    results[case] = False
                    continue
            response = send(http, chat, case)
            delta = attempts - before
            print(f"HTTP {response.status_code}, Versuche {dict(delta)}")
            if response.status_code != 201:
                print("Kein auswertbares Chat-Ergebnis.")
                results[case] = False
                # Ohne Providerantwort ist ein Durchlauf der übrigen Fälle
                # erst sinnvoll, wenn der Transport wieder erreichbar ist.
                if not received["text"]:
                    break
                continue
            message = response.json()["assistant_message"]
            web_sources = [s for s in message["sources"] if s["type"] == "web"]
            print(message["content"])
            for source in web_sources:
                print(f"{urlsplit(source['url']).hostname}: {source['text'][:320]}")
            if case == 13:
                results[case] = delta["tavily"] == 1 and not web_sources and "keine zuverlässig" in message["content"]
            else:
                results[case] = delta["tavily"] == 1 and bool(web_sources)
                results[case] &= "fehlt eine verlässliche Ergänzung" not in message["content"]
                if case == 5:
                    results[case] &= "√(25) = 5" in message["content"]
                if case == 6:
                    results[case] &= any((urlsplit(s["url"]).hostname or "").endswith("python.org")
                                         for s in web_sources)
                if case == 4:
                    results[case] &= len([s for s in message["sources"] if s["type"] == "pdf"]) == 2
                if case in (3, 10):
                    examples = re.findall(r"(?im)^(?:\*\*Eigenes Beispiel\*\*|Beispiel\s*:)", message["content"])
                    results[case] &= len(examples) >= 2
            print("Strukturprüfung", "OK" if results[case] else "offen oder fehlgeschlagen", flush=True)
    print(f"\nHTTP-Versuche {dict(attempts)}, Providerantworten {dict(received)}")
    print(f"Strukturprüfung bestanden {sum(results.values())}/{len(args.cases)}. "
          "Fachliche Qualität anhand der ausgegebenen Belege separat prüfen.")
    return 0 if len(results) == len(args.cases) and all(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

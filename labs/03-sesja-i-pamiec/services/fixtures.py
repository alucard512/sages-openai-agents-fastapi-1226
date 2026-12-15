#!/usr/bin/env python3

from datetime import date

# Stała "dzisiejsza data" - okno zwrotu jest deterministyczne (jak w lab 02).
TODAY = date(2026, 12, 15)
RETURN_WINDOW_DAYS = 14  # zwrot: 14 dni od dostarczenia
COMPLAINT_WINDOW_DAYS = 730  # reklamacja (rękojmia): 2 lata od dostarczenia
AUTO_ACCEPT_MAX_TOTAL = 200.0  # zwrot do tej kwoty w oknie jest akceptowany automatycznie

DEFAULT_PREFS = {"lang": "pl", "tone": "swobodny", "verbosity": "krótko", "notify_channel": "email"}

# login: etykieta na ekranie logowania (u1, u2, u3 - klienci, e1, e2 - pracownicy).
USERS = {
    1: {"user_id": 1, "login": "u1", "name": "Anna Kowalska", "email": "anna.kowalska@example.com", "role": "customer"},
    2: {"user_id": 2, "login": "u2", "name": "Jan Nowak", "email": "jan.nowak@example.com", "role": "customer"},
    3: {"user_id": 3, "login": "u3", "name": "Ewa Wiśniewska", "email": "ewa.wisniewska@example.com", "role": "customer"},  # bez zamówień
    101: {"user_id": 101, "login": "e1", "name": "Marta Zielińska", "email": "marta.zielinska@sklep.example.com", "role": "employee"},
    102: {"user_id": 102, "login": "e2", "name": "Piotr Wójcik", "email": "piotr.wojcik@sklep.example.com", "role": "employee"},
}

ORDERS = {
    1001: {
        "order_id": 1001, "user_id": 1, "status": "w realizacji", "tracking_id": None,
        "item": "Słuchawki bezprzewodowe", "total": 249.00, "delivered_at": None,
    },
    1002: {
        "order_id": 1002, "user_id": 1, "status": "wysłane", "tracking_id": "PL123456789",
        "item": "Klawiatura mechaniczna", "total": 389.00, "delivered_at": None,
    },
    1003: {  # dostarczone 5 dni temu - w oknie zwrotu, 899 zł -> ścieżka z człowiekiem
        "order_id": 1003, "user_id": 2, "status": "dostarczone", "tracking_id": "PL987654321",
        "item": "Monitor 27 cali", "total": 899.00, "delivered_at": "2026-12-10",
    },
    1004: {  # dostarczone ponad 50 dni temu - poza oknem zwrotu, w okresie rękojmi
        "order_id": 1004, "user_id": 2, "status": "dostarczone", "tracking_id": "PL555000111",
        "item": "Mysz bezprzewodowa", "total": 129.00, "delivered_at": "2026-10-20",
    },
    1005: {
        "order_id": 1005, "user_id": 1, "status": "anulowane", "tracking_id": None,
        "item": "Etui na telefon", "total": 79.00, "delivered_at": None,
    },
    1006: {  # dostarczone 3 dni temu, 159 zł -> ścieżka auto-accept
        "order_id": 1006, "user_id": 1, "status": "dostarczone", "tracking_id": "PL222333444",
        "item": "Powerbank 20000 mAh", "total": 159.00, "delivered_at": "2026-12-12",
    },
}

TRACKING = {
    "PL123456789": {"carrier": "InPost", "location": "Sortownia Warszawa", "eta": "jutro"},
    "PL987654321": {"carrier": "DPD", "location": "Odbiorca", "eta": "dostarczone"},
    "PL555000111": {"carrier": "DPD", "location": "Odbiorca", "eta": "dostarczone"},
    "PL222333444": {"carrier": "InPost", "location": "Paczkomat WAW01M", "eta": "dostarczone"},
}

FAQ = [
    {"id": "zwrot-termin", "topic": "Zwroty - termin",
     "keywords": ["zwrot", "zwrócić", "odstąpienie", "termin", "dni"],
     "text": "Na zwrot towaru masz 14 dni od dostarczenia zamówienia."},
    {"id": "zwrot-koszty", "topic": "Zwroty - koszty",
     "keywords": ["koszt", "odesłanie", "wysyłka", "zwrot"],
     "text": "Koszt odesłania paczki przy zwrocie pokrywa kupujący."},
    {"id": "zwrot-pieniadze", "topic": "Zwroty - zwrot środków",
     "keywords": ["pieniądze", "środki", "refundacja", "zwrot", "kiedy"],
     "text": "Pieniądze zwracamy w ciągu 7 dni roboczych od przyjęcia zwrotu, tą samą metodą płatności."},
    {"id": "zwrot-stan", "topic": "Zwroty - stan towaru",
     "keywords": ["stan", "używany", "opakowanie", "kompletny", "zwrot"],
     "text": "Zwracany towar musi być kompletny i bez śladów użytkowania."},
    {"id": "reklamacja", "topic": "Reklamacje",
     "keywords": ["reklamacja", "reklamować", "wada", "uszkodzony", "rękojmia", "zepsuty"],
     "text": "Na reklamację masz 2 lata od zakupu (rękojmia). Rozpatrujemy ją w ciągu 14 dni."},
    {"id": "dostawa", "topic": "Dostawa",
     "keywords": ["dostawa", "dostarczenie", "kurier", "czas", "darmowa"],
     "text": "Standardowa dostawa trwa 2-3 dni robocze, a od 200 zł jest darmowa."},
    {"id": "anulowanie", "topic": "Anulowanie zamówienia",
     "keywords": ["anulowanie", "anulować", "odwołać", "zamówienie"],
     "text": "Zamówienie możesz anulować do momentu wysyłki (status 'w realizacji')."},
    {"id": "platnosci", "topic": "Płatności",
     "keywords": ["płatność", "zapłacić", "blik", "karta", "przelew", "pobranie"],
     "text": "Akceptujemy BLIK, karty i przelew; płatność przy odbiorze jest niedostępna."},
    {"id": "wymiana", "topic": "Wymiana towaru",
     "keywords": ["wymiana", "wymienić", "rozmiar", "inny"],
     "text": "Bezpośredniej wymiany nie realizujemy - złóż zwrot i zamów nowy produkt."},
    {"id": "adres", "topic": "Zmiana adresu",
     "keywords": ["adres", "zmiana", "zmienić"],
     "text": "Adres dostawy można zmienić do momentu wysyłki zamówienia, kontaktując się z obsługą."},
]

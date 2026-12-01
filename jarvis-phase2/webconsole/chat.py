"""Chat: a thin router in front of the REAL, already-built Jarvis pipeline.

This does not implement a second Jarvis. Every answer comes from one of:

  * jarvis.shadow.ShadowRunner.handle(intent)  -- the exact SHADOW pipeline
    verified in Phase 2C/2D (planner -> ContextCompiler -> capability
    registry -> Action Firewall). ContextCompiler already deterministically
    resolves entity ("vireon"), task/proposal, agenda, and capability-gap
    questions from keywords; passing the operator's message straight into it
    reuses that exact routing rather than shortcutting it.
  * jarvis.operator.OperatorSession -- for "pending proposals" and
    "why was proposal N created", which need the human_approver-only
    ai_get_pending_actions() surface ShadowRunner does not call.

Which of these to use is decided by intents.classify() -- a small, explicit
Turkish/English capability table (see intents.py), not a growing pile of
if/elif substring checks. Only for JUDGEMENT-shaped requests with no
retrievable topic does this return REQUIRES_REASONING_CAPABILITY --
truthfully, never a fabricated answer.

`route()` returns the final, complete answer. `stream()` wraps it with the
real intermediate steps as status events, for the UI's streamed presentation
-- see app.py's /api/chat/stream. Both call the exact same underlying logic,
so the streamed and non-streamed paths can never disagree.
"""
from __future__ import annotations

import re
from typing import Any, Iterator

import intents
import ajan
import conversation
import turkish_reply

from jarvis import conversation_memory, gunluk

ACTION_ID_RE = re.compile(r"\b(\d{1,10})\b")

STAGE_LABELS = {
    "PROPOSALS": ("Bekleyen öneriler kontrol ediliyor",),
    "WHY": ("İlgili öneri aranıyor", "Kanıtlar okunuyor"),
    "JUDGEMENT_GROUNDED": ("Şirket kayıtları okunuyor", "Kanıtlar değerlendiriliyor"),
    "JUDGEMENT_UNGROUNDED": (),
    "INSPECT_OR_STATUS": ("Şirket kayıtları okunuyor", "Kanıtlar doğrulanıyor"),
    "UNCLASSIFIED": ("Şirket kayıtları okunuyor",),
    "TASARIM": ("Şablon kütüğü okunuyor", "Üretilebilirlik denetleniyor"),
}


def _answer(kind: str, **fields: Any) -> dict[str, Any]:
    return {"kind": kind, **fields}


def _tasarim_cevabi(text: str) -> dict[str, Any]:
    """Tasarım isteğine GERÇEK bir cevap üretir — kütüğe bakarak.

    Panelde "katalog istiyorum" yazıldığında bugüne kadar hiçbir şey
    olmuyordu: cümle hiçbir yeteneğe uymuyor, Company Memory'de "katalog"
    diye kanıt aranıyor, bulunamayınca boş dönüyordu.

    Artık cevap kütükten geliyor ve üç durumu ayırıyor. Hiçbirinde
    uydurma yok; eksik olan neyse adıyla söyleniyor.
    """
    from jarvis import tasarim

    tur = tasarim.is_turu_cikar(text)
    try:
        ozet = tasarim.kutuk_ozet()
        hepsi = tasarim.kutuk()
    except Exception as exc:  # noqa: BLE001
        return _answer("ERROR", message=f"şablon kütüğü okunamadı: {exc}")

    if not tur:
        # Ne istendiği çıkarılamadı: TAHMİN ETME, seçenekleri göster.
        uretilebilir = sorted({k["is_turu"] for k in hepsi if k["uretilebilir"]})
        tanimli = sorted({k["is_turu"] for k in hepsi})
        return _answer(
            "TASARIM",
            message=("Ne üretmemi istediğinizi cümleden çıkaramadım. "
                     f"Kütükte {ozet['toplam']} şablon tanımlı, "
                     f"{ozet['hazir']} tanesi bugün üretilebilir."),
            uretilebilir=uretilebilir, tanimli=tanimli)

    eslesen = [k for k in hepsi if k["is_turu"] == tur]
    hazir = [k for k in eslesen if k["uretilebilir"]]

    if hazir:
        k = hazir[0]
        alanlar = list((k.get("alan_haritasi") or {}).keys()) or k["beklenen_alanlar"]
        return _answer(
            "TASARIM",
            message=(f"«{k['ad']}» şablonu hazır ({k['sablon_kodu']}). "
                     "Üretmek için şu alanların içeriği gerekiyor."),
            is_turu=tur, sablon=k["sablon_kodu"], olcu=f"{k['en']}x{k['boy']}",
            gereken_alanlar=alanlar,
            marka_kurali=k.get("marka_kurallari"),
            mevzuat_kurali=k.get("mevzuat_kurallari"),
            not_=("Metin önce mevzuat kapısından geçer; geçemezse tasarım "
                  "üretilmez. Üretilen tasarımı yalnız siz onaylayabilirsiniz."))

    if eslesen:
        k = eslesen[0]
        olcu = (f"{k['en_mm']}x{k['boy_mm']} mm @{k['dpi']} dpi"
                if k.get("en_mm") else f"{k['en']}x{k['boy']} px")
        return _answer(
            "TASARIM",
            message=(f"«{k['ad']}» kütükte TANIMLI ama henüz üretilemiyor. "
                     "Şartnamesi hazır; eksik olan tek şey bu ölçüde bir "
                     "Canva tasarımı açıp alanlarını işaretlemek."),
            is_turu=tur, sablon=k["sablon_kodu"], olcu=olcu,
            gereken_alanlar=k["beklenen_alanlar"],
            motor=k.get("motor"),
            marka_kurali=k.get("marka_kurallari"),
            mevzuat_kurali=k.get("mevzuat_kurallari"))

    return _answer(
        "TASARIM",
        message=(f"'{tur}' kütükte hiç tanımlı değil. Önce şartnamesi "
                 "yazılmalı: ölçü, doldurulacak alanlar, marka ve mevzuat "
                 "kuralı."),
        is_turu=tur)


def _kurul_cevabi(text: str) -> dict[str, Any] | None:
    """Kurul çağrısı ya da kurul sonucu sorusu. Model çağrısı YOK, anında döner.

    01.12.2026 sahip: "Bir konu tartışılması gerektiğinde tüm AI'lar tartışsın."
    "kurul: <konu>" ya da "tartışın: <konu>" isteği kuyruğa bırakır; toplantıyı
    lcarlie-kurul.path ile scripts/kurul-tartisma.py yapar (10-15 dk).
    """
    from jarvis import kurul_tartisma as kt
    konu = kt.tetik(text)
    if konu:
        try:
            kimlik = kt.istek_birak(konu)
        except OSError as exc:
            metin = "Kurulu toplayamadım: istek kaydedilemedi (%s)." % exc
        else:
            sirada = kt.bekleyen_sayisi() - 1
            metin = ("Kurulu topladım: Claude, ChatGPT ve Gemini bu konuyu iki tur tartışacak, "
                     "sonra kurul başkanı ortak kararı yazacak. Yaklaşık 10-15 dakika sürer%s. "
                     "Sonuç telefonuna bildirim ve e-posta olarak gelecek; burada “kurul sonucu” "
                     "yazarak da okuyabilirsin. (Kayıt: %s)"
                     % (" (önünde %d kurul var)" % sirada if sirada > 0 else "", kimlik))
    elif kt.sonuc_sorusu_mu(text):
        son = kt.son_sonuc()
        bekleyen = kt.bekleyen_sayisi()
        if not son:
            metin = "Henüz biten bir kurul yok." + (" %d kurul sürüyor." % bekleyen if bekleyen else "")
        elif son.get("durum") != "TAMAM":
            metin = "Son kurul toplanamadı: %s\nKonu: %s" % (son.get("hata"), son.get("konu"))
        else:
            metin = ("KONU: %s\nKURUL: %s · başkan %s\n\n%s"
                     % (son["konu"], ", ".join(son.get("uyeler") or []), son.get("baskan"), son["sentez"]))
            if bekleyen:
                metin += "\n\n(Şu an %d kurul daha sürüyor.)" % bekleyen
    else:
        return None
    return _answer("ANSWER", answer=metin, text=metin, intent="KURUL", status="ANSWERED",
                   model=None, model_calls=0, external_actions=0)


def route(message: str, runtime, operator) -> dict[str, Any]:
    """runtime: jarvis.shadow.ShadowRunner instance. operator: jarvis.operator.OperatorSession."""
    text = (message or "").strip()
    if not text:
        return _answer("ERROR", message="Bir mesaj yazın.")

    kurul = _kurul_cevabi(text)
    if kurul:
        _remember(text, kurul)
        return kurul

    capability = intents.classify(text)

    if capability == "TASARIM":
        # 🔴 Model çağrısı YOK. Cevap tamamen kütükten; uydurma imkânsız.
        sonuc = _tasarim_cevabi(text)
        _remember(text, sonuc)
        return sonuc

    if capability == "WHY":
        match = ACTION_ID_RE.search(text)
        if not match:
            return _answer("ERROR", message="Öneri numarası bulunamadı.")
        proposal = operator.inspect(int(match.group(1)))
        if proposal is None:
            return _answer("ANSWER", source="operator.inspect", data=None,
                           text=f"{match.group(1)} numaralı öneri bekleyenler arasında bulunamadı "
                                "(zaten karara bağlanmış olabilir).")
        return _answer("ANSWER", source="operator.inspect", data=proposal,
                       text=(f"{proposal['action_id']} numaralı öneri: "
                            f"{proposal['payload'].get('reason') or 'Açıklama bulunamadı.'}"))

    if capability == "PROPOSALS":
        pending = operator.list_pending()
        return _answer("ANSWER", source="operator.list_pending", data=pending,
                       text=(f"{len(pending)} öneri onayınızı bekliyor." if pending
                             else "Bekleyen öneri yok."))

    # Every intent goes to the conversational router, GENERAL_REASONING
    # included. It used to be the one exception, and it fell through to the
    # Phase 2 shadow path below, which answers a chat message with whatever
    # Company Memory happened to return -- "Naber" came back as
    # "1 kayıt bulundu (kaynak: postgres:decision_summary)".
    result = conversation.route(text, runtime)
    result = _turkish_result(result)
    _remember(text, result)
    return result

    if capability == "JUDGEMENT":
        # A judgement question with no grounded topic word cannot be answered
        # from retrievable data. If it DOES carry a topic, fall through to
        # the real Jarvis pipeline below -- e.g. "Vireon için ne öneriyorsun?"
        # still has an entity to resolve.
        has_topic = any(term in intents.normalize(text) for term in
                        ("vireon", "durum", "sistem", "gündem", "gundem", "task", "proposal"))
        if not has_topic:
            return _answer("REQUIRES_REASONING_CAPABILITY",
                           message=("Bu soru bir KONUYA bağlanmadığı için şirket verisinden "
                                    "cevaplanamıyor. Model bağlı ve çalışıyor; eksik olan "
                                    "hangi ürün, kanal ya da dönem hakkında konuştuğumuz. "
                                    "Konuyu yazın, aynı soruyu kanıta bağlayıp cevaplayayım "
                                    "(ör. \"HYDRAVIE için ne öneriyorsun?\")."))

    result = runtime.handle(text)
    envelope = result["envelope"]
    context = result["context"]
    facts = context.get("facts") or []
    capability_analysis = context.get("capability_analysis")

    summary_parts = []
    if context.get("entity"):
        summary_parts.append(f"Varlık: {context['entity']}")
    if capability_analysis:
        gaps = capability_analysis.get("gaps") or []
        summary_parts.append(
            f"{len(capability_analysis.get('required_capabilities', []))} yetenek incelendi, "
            f"{len(gaps)} eksik/bloke." if gaps else "İncelenen yeteneklerde eksik yok."
        )
    elif facts:
        summary_parts.append(f"{len(facts)} kayıt bulundu (kaynak: {', '.join(envelope['evidence_refs'])}).")
    else:
        summary_parts.append("İlgili kayıt bulunamadı.")

    return _answer("ANSWER", source="jarvis.shadow",
                   text=" ".join(summary_parts),
                   data={"envelope": envelope, "context": context, "shadow": result.get("shadow"),
                        "capability": result.get("capability")})


def _remember(message: str, result: dict[str, Any]) -> None:
    """One place records the thread, so every surface -- streamed or not --
    remembers the same conversation."""
    conversation_memory.record(message, result.get("answer") or result.get("text") or "",
                               intent=str(result.get("intent") or ""))


def _turkish_result(result: dict[str, Any]) -> dict[str, Any]:
    """Repair English model prose before it enters the UI or conversation history."""
    answer = result.get("answer") or result.get("text")
    if not isinstance(answer, str) or not turkish_reply.is_english_prose(answer):
        return result

    def rewrite(draft: str) -> str:
        reply = conversation._router().synthesize(
            draft, (), system=turkish_reply.REWRITE_SYSTEM, max_tokens=900)
        return reply.answer

    cleaned = turkish_reply.ensure(answer, rewrite)
    return {**result, "answer": cleaned, "text": cleaned}


def stream(message: str, runtime, operator) -> Iterator[dict[str, Any]]:
    """Yields {"type": "stage", "label": ...} events, then exactly one
    {"type": "done", "result": <route() output>} event.

    Coarse-grained by design: jarvis.shadow / jarvis.operator are not
    instrumented internally (they stay untouched), so stages describe the
    real step about to run, not a token-by-token trace. This is the same
    wire shape a future token-streaming model router would extend --
    additional {"type": "token", "delta": ...} events between stages and
    "done", nothing else changes.
    """
    text = (message or "").strip()
    kurul = _kurul_cevabi(text) if text else None
    if kurul:
        _remember(text, kurul)
        yield {"type": "token", "delta": kurul["answer"]}
        yield {"type": "done", "result": kurul}
        return
    capability = intents.classify(text) if text else "UNCLASSIFIED"
    if capability == "JUDGEMENT":
        has_topic = any(term in intents.normalize(text) for term in
                        ("vireon", "durum", "sistem", "gündem", "gundem", "task", "proposal"))
        capability = "JUDGEMENT_GROUNDED" if has_topic else "JUDGEMENT_UNGROUNDED"
    decision = conversation.classify(text)
    # 🔴 12.11.2026: sohbet artik arac kullanan ajanda (webconsole/ajan.py).
    # Eylem istekleri (guvenlik duvari -> onay) ve ajans teslimleri eski
    # yolda kalir; ajan baslayamazsa (SDK yok, API dusuk) eski yol cevaplar.
    if text and ajan.ACIK and decision.intent not in (conversation.ACTION_REQUEST,
                                                      conversation.AGENCY_REQUEST):
        try:
            for frame in ajan.stream(text, conversation._memory(runtime),
                                     conversation_memory.history(turns=ajan.GECMIS_TUR)):
                if frame.get("type") == "done":
                    _remember(text, frame.get("result") or {})
                yield frame
            return
        except ajan.AjanKullanilamaz as hata:
            gunluk.yut("chat", "ajan", hata, neden="ajan baslayamadi, eski yol cevaplar",
                       agirlik=gunluk.AGIRLIK_ARIZA)
    if decision.intent in (conversation.SIMPLE_CONVERSATION,
                           conversation.GENERAL_REASONING):
        # Inspect the opening passage before releasing tokens. Turkish answers
        # keep streaming; English drafts remain private until rewritten.
        #
        # 🔴 KAPI IKI AYRI KANITLA ACILIR -- DEGISTI 16.10.2026.
        # Tek kural `len >= 140 and not is_english_prose(...)` idi ve kisa
        # cevaplarda akisi TAMAMEN olduruyordu. Olculdu:
        #   "selam nasil gidiyor" -> 106 karakter, panelde parca=1 (akmadi)
        #   "merhaba"             ->  70 karakter, panelde parca=1 (akmadi)
        # Ikisi de 140'a ulasmadigi icin tek blok geldi; ilk kelime
        # 0,80 sn yerine 1,20 sn'de gorundu. Yani akis yazilmisti ama
        # sahibin en cok yazdigi mesaj tipinde HIC calismiyordu.
        #
        # 1) POZITIF Turkce kaniti (`looks_turkish`) -> hemen akit.
        #    Bir Turkce islev sozcugu gormek, 140 karakter boyunca
        #    Ingilizce GORMEMEKTEN daha guclu bir kanittir.
        # 2) Kanit gelmezse eski muhafazakar kural aynen durur: 140
        #    karakter sonra Ingilizce degilse akit. Ingilizce taslak
        #    hala kullaniciya sizmaz -- sizan taslak `done`'da
        #    `_turkish_result` ile yeniden yazilir.
        opening: list[str] = []
        streaming_turkish = False
        for frame in conversation.stream_chat(text, decision.intent):
            if frame.get("type") == "token":
                if streaming_turkish:
                    yield frame
                else:
                    opening.append(frame.get("delta") or "")
                    sample = "".join(opening)
                    if (turkish_reply.looks_turkish(sample)
                            or (len(sample) >= 140
                                and not turkish_reply.is_english_prose(sample))):
                        streaming_turkish = True
                        yield {"type": "token", "delta": sample}
                continue
            if frame.get("type") == "done":
                result = _turkish_result(frame.get("result") or {})
                _remember(text, result)
                if not streaming_turkish:
                    yield {"type": "token", "delta": result.get("answer") or result.get("text") or ""}
                yield {**frame, "result": result}
            else:
                yield frame
        return
    for label in STAGE_LABELS.get(capability, STAGE_LABELS["UNCLASSIFIED"]):
        yield {"type": "stage", "label": label}
    yield {"type": "done", "result": route(message, runtime, operator)}

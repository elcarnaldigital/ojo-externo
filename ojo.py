#!/usr/bin/env python3
"""OJO DE GITHUB — tercera capa de la vigilancia externa de
El Carnal Digital (2026-12-30, EN PRUEBA).

Corre en GitHub Actions (infraestructura de Microsoft, fuera de
Cloudflare y fuera de la VM de la casa) con cron nominal de 5 min.
El reloj de GitHub es de BUENA VOLUNTAD: su documentación advierte
que el evento schedule puede atrasarse bajo carga y que corridas
encoladas pueden descartarse; mediciones públicas muestran atrasos
de decenas de minutos y huecos de horas. Este ojo es, por diseño,
la capa GRUESA: caza silencios largos, no precisión de minutos.

En cada corrida:
  1. Lee el latido PÚBLICO de los dos vigías (Vigía Noche y Vigía
     Día) en sus /estado de workers.dev — sin ninguna llave: lee lo
     que cualquier visitante puede leer —.
  2. Revisa el principal directo (panel y www).
  3. Reporta a la casa por webhook firmado con el OIDC de GitHub
     Actions (JWT efímero de la corrida; NO hay ninguna llave
     guardada en este repo ni en secretos): un latido por corrida,
     la alerta cuando un episodio abre y el cierre cuando sana.

Condiciones de alerta (espejo del lector local de los vigías):
  A · AMBOS ojos con el latido más viejo que su última ranura
      debida + 30 min (un solo ojo caído NO alerta aquí: esa
      excepción es del lector local y de su relevo).
  B · Algún ojo trae un episodio de falla abierto en su estado.
  C · Panel o www no responden desde aquí.
Si hay alerta NUEVA (transición: el receptor no traía abierto un
episodio con las mismas condiciones), la corrida sale con código
1 a propósito: GitHub manda su notificación estándar de «flujo
fallido» al correo principal de la cuenta (el de la empresa).
Mientras el episodio sigue abierto, las corridas reportan la
alerta al receptor pero salen con código 0: UN correo por
episodio, no uno por corrida. Las alertas NUNCA van a un destino
personal de nadie: van al receptor de la casa (webhook) y a ese
correo de la empresa.

Modo prueba (prueba de fuego): si el /estado del receptor trae una
marca de prueba armada y vigente, la corrida lee los extremos de
ficción del propio receptor (un estado de vigía con latido de
2020) y reporta el episodio como «prueba-fuego» por la misma ruta
real. La marca la arma la casa por su API y se consume una vez.

Sin dependencias: solo la biblioteca estándar de Python.
Hecho por El Carnal Digital.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

UTC = timezone.utc

RECEPTOR_DEF = "https://elcarnal-ojo-github.elcarnal-taller-b.workers.dev"
URL_C_DEF = "https://elcarnal-vigia-externo.elcarnal-taller-c.workers.dev/estado"
URL_D_DEF = "https://elcarnal-vigia-externo.elcarnal-taller-d.workers.dev/estado"
URL_PANEL_DEF = "https://panel.elcarnaldigital.com/"
URL_PAGINA_DEF = "https://www.elcarnaldigital.com/"
AUDIENCIA = "ojo-github-receptor"
UMBRAL_ATRASO_MIN = 30

# Bloques UTC de cada ojo (su cron): Noche 00–11, Día 12–23.
BLOQUES = {"noche": set(range(0, 12)), "dia": set(range(12, 24))}


def parse_iso(texto):
    if not texto:
        return None
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except Exception:
        return None


def traer_json(url, segundos=15):
    req = urllib.request.Request(url, headers={
        "User-Agent": "OjoGitHub-ElCarnalDigital/1.0"})
    with urllib.request.urlopen(req, timeout=segundos) as r:
        return json.loads(r.read().decode("utf-8"))


def traer_status(url, segundos=15):
    req = urllib.request.Request(url, headers={
        "User-Agent": "OjoGitHub-ElCarnalDigital/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=segundos) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def ultima_ranura_debida(ahora, horas):
    """La ranura de 5 min más reciente (<= ahora) dentro del bloque
    del ojo; busca hasta 48 h atrás (cruza el cambio de día)."""
    base = ahora.replace(second=0, microsecond=0)
    base = base - timedelta(minutes=base.minute % 5)
    for i in range(0, 48 * 12 + 1):
        slot = base - timedelta(minutes=5 * i)
        if slot.hour in horas:
            return slot
    return None


def ojo_caido(estado, ahora, horas):
    """(caído, atraso_min): el ojo está caído si su latido es más
    viejo que su última ranura debida + el umbral."""
    if not isinstance(estado, dict):
        return True, None
    latido = parse_iso(estado.get("latido"))
    if latido is None:
        return True, None
    debida = ultima_ranura_debida(ahora, horas)
    if debida is None:
        return False, None
    atraso = (debida - latido).total_seconds() / 60.0
    return atraso > UMBRAL_ATRASO_MIN, round(atraso, 1)


def token_oidc():
    """JWT efímero de la corrida (OIDC de GitHub Actions). En
    pruebas fuera de Actions se acepta OJO_TOKEN del entorno."""
    directo = os.environ.get("OJO_TOKEN")
    if directo:
        return directo
    url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
    tok = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if not url or not tok:
        return None
    sep = "&" if "?" in url else "?"
    req = urllib.request.Request(
        url + sep + "audience=" + AUDIENCIA,
        headers={"Authorization": "Bearer " + tok,
                 "User-Agent": "OjoGitHub-ElCarnalDigital/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8")).get("value")


def post_aviso(receptor, token, cuerpo):
    data = json.dumps(cuerpo).encode("utf-8")
    req = urllib.request.Request(
        receptor.rstrip("/") + "/aviso", data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + (token or ""))
    # SIN este User-Agent, Cloudflare corta el POST en el borde
    # con su error 1010 (firma de urllib) ANTES de llegar al
    # receptor: fue la causa de que la primera corrida real
    # (2026-12-31T00:38Z) reportara en silencio y no asentara
    # nada — probado por discriminación contra el receptor vivo
    # (mismo POST: sin UA → 403 «error code: 1010»; con UA →
    # 401 del propio receptor). traer_json/traer_status ya lo
    # traían; post_aviso era la única ruta sin él.
    req.add_header("User-Agent", "OjoGitHub-ElCarnalDigital/1.0")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {}
    except Exception as e:
        return None, {"error": str(e)[:160]}


def main():
    ahora_txt = os.environ.get("OJO_AHORA")
    ahora = parse_iso(ahora_txt) if ahora_txt else datetime.now(UTC)
    receptor = os.environ.get("OJO_RECEPTOR_URL", RECEPTOR_DEF)

    # 0) Estado del receptor: trae la marca de prueba (si está
    # armada) y si hay un episodio abierto (para cerrar al sanar).
    rec = {}
    try:
        rec = traer_json(receptor.rstrip("/") + "/estado") or {}
    except Exception:
        rec = {}
    prueba = rec.get("prueba") or {}
    en_prueba = bool(prueba.get("id")) and \
        (parse_iso(prueba.get("expira")) or ahora) > ahora
    episodio_previo = rec.get("episodio")

    # Guardia de la prueba de fuego: si el receptor trae un
    # episodio REAL abierto (tipo «alerta»), la corrida NO entra
    # en modo prueba — la ficción jamás pisa un episodio real —;
    # corre normal y la marca queda armada para la corrida
    # siguiente, ya sin episodio.
    prueba_bloqueada = False
    if en_prueba and isinstance(episodio_previo, dict) \
            and episodio_previo.get("tipo") == "alerta":
        en_prueba = False
        prueba_bloqueada = True

    url_c = os.environ.get("OJO_URL_ESTADO_C", URL_C_DEF)
    url_d = os.environ.get("OJO_URL_ESTADO_D", URL_D_DEF)
    if en_prueba:
        ficcion = receptor.rstrip("/") + "/prueba/estado-viejo"
        url_c = os.environ.get("OJO_URL_ESTADO_C", ficcion)
        url_d = os.environ.get("OJO_URL_ESTADO_D", ficcion)

    # 1) Latidos de los vigías.
    est_c = est_d = None
    try:
        est_c = traer_json(url_c)
    except Exception:
        est_c = None
    try:
        est_d = traer_json(url_d)
    except Exception:
        est_d = None
    caido_c, atraso_c = ojo_caido(est_c, ahora, BLOQUES["noche"])
    caido_d, atraso_d = ojo_caido(est_d, ahora, BLOQUES["dia"])

    condiciones = []
    detalle = {
        "noche": {"latido": (est_c or {}).get("latido"),
                  "atraso_min": atraso_c, "caido": caido_c},
        "dia": {"latido": (est_d or {}).get("latido"),
                "atraso_min": atraso_d, "caido": caido_d},
    }
    if prueba_bloqueada:
        detalle["prueba_bloqueada_por_episodio_real"] = True
    if caido_c and caido_d:
        condiciones.append("ambos-vigias-caidos")
    for clave, est in (("noche", est_c), ("dia", est_d)):
        ep = (est or {}).get("episodio")
        if ep:
            condiciones.append("falla-viva-" + clave)
            detalle[clave]["episodio"] = ep

    # 2) El principal, directo.
    if not en_prueba:
        for nombre, url in (
                ("panel", os.environ.get("OJO_URL_PANEL", URL_PANEL_DEF)),
                ("pagina", os.environ.get("OJO_URL_PAGINA", URL_PAGINA_DEF))):
            st = traer_status(url)
            detalle[nombre] = {"status": st}
            if st is None or not (200 <= st < 400):
                condiciones.append("principal-" + nombre)

    corrida = ahora.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    run_url = None
    if os.environ.get("GITHUB_RUN_ID"):
        run_url = "%s/%s/actions/runs/%s" % (
            os.environ.get("GITHUB_SERVER_URL", "https://github.com"),
            os.environ.get("GITHUB_REPOSITORY", ""), os.environ["GITHUB_RUN_ID"])

    if condiciones:
        tipo = "alerta"
    elif episodio_previo:
        tipo = "cierre"
    else:
        tipo = "latido"
    cuerpo = {
        "tipo": tipo, "prueba": en_prueba,
        "id_prueba": prueba.get("id") if en_prueba else None,
        "condiciones": condiciones, "detalle": detalle,
        "corrida_en": corrida, "run_url": run_url,
    }

    # 3) Reporte a la casa (webhook firmado OIDC), con UN reintento.
    token = None
    try:
        token = token_oidc()
    except Exception:
        token = None
    intentos = 1 if os.environ.get("OJO_REINTENTO") == "0" else 2
    st, resp = None, {}
    for i in range(intentos):
        st, resp = post_aviso(receptor, token, cuerpo)
        if st and 200 <= st < 300:
            break
        if i + 1 < intentos:
            time.sleep(20)
    print(json.dumps({"tipo": tipo, "condiciones": condiciones,
                      "prueba": en_prueba, "aviso_http": st,
                      "respuesta": resp}, ensure_ascii=False))

    # ORDEN QUE MANDA (corrección B1, rondas 2–3 de la Puerta):
    # primero se mira si el reporte LLEGÓ. Si el POST al receptor
    # falló (503, red caída, lo que sea), la corrida sale 0 SIEMPRE
    # — también en transición y también en prueba de fuego —:
    # sin el receptor no hay dedupe posible (él es el almacén del
    # dedupe; si no asentó el episodio, la corrida siguiente
    # volvería a ser «transición» y cada corrida sería un correo
    # de «flujo fallido» al buzón de la empresa durante toda la
    # falla). Ese silencio lo caza el lector de la casa como «ojo
    # callado» al pasar el umbral (180 min provisional): ese es el
    # mecanismo, no el correo.
    reporte_ok = bool(st and 200 <= st < 300)
    if not reporte_ok:
        print("aviso: el reporte al receptor falló (http=%s); la "
              "corrida sale 0 y el silencio lo levanta el lector "
              "de la casa como «ojo callado»." % st)
        return 0

    # Con el reporte asentado, la salida 1 es SOLO la transición a
    # episodio (o la prueba de fuego, de un solo disparo): GitHub
    # avisa por correo en cada corrida fallida, y un episodio de
    # un fin de semana no puede ser decenas de correos al buzón de
    # la empresa. Mientras el episodio sigue abierto con las
    # mismas condiciones, la corrida reporta y sale 0.
    firma = sorted(condiciones)
    firma_previa = None
    if isinstance(episodio_previo, dict) \
            and episodio_previo.get("tipo") == "alerta":
        firma_previa = sorted(episodio_previo.get("condiciones") or [])
    es_transicion = bool(condiciones) and firma != firma_previa
    if en_prueba and condiciones:
        return 1  # la prueba de fuego «falla» a propósito, una vez
    if es_transicion:
        return 1  # alerta nueva: que el correo de GitHub avise
    return 0


if __name__ == "__main__":
    sys.exit(main())

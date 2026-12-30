# Ojo de GitHub — El Carnal Digital

Tercera capa de la **vigilancia externa** de El Carnal Digital, en
prueba. Un flujo de GitHub Actions (infraestructura de Microsoft)
que cada ~5 minutos:

1. Lee el **latido público** de los dos vigías de la empresa
   (Vigía Noche y Vigía Día) en sus endpoints `/estado` de
   workers.dev — información ya pública, sin ninguna llave —.
2. Revisa que respondan las superficies públicas principales
   (el panel y la página).
3. Reporta a la casa por un **webhook firmado con el OIDC de
   GitHub Actions**: un JWT efímero que nace y muere en cada
   corrida. **Este repositorio no contiene ninguna llave, token ni
   secreto**, y no usa GitHub Secrets.

Si algo cae, la corrida falla a propósito para que GitHub avise al
correo de la empresa, y el webhook asienta la excepción en la
bandeja interna de la casa. Ninguna alerta va a destinos
personales.

**Honestidad del reloj:** GitHub no promete exactitud en sus
cronogramas — el evento `schedule` puede atrasarse y las corridas
pueden descartarse —. Este ojo es la capa gruesa del sistema de
vigilancia: caza silencios largos desde un tercer proveedor,
independiente de Cloudflare. Las capas finas viven en otra parte.

Sin licencia: el código es visible para que cualquiera compruebe
que no guarda secretos ni datos, pero **no se concede permiso de
uso, copia ni redistribución**. © 2026 El Carnal Digital.

---

*Third external-watch layer for El Carnal Digital: a GitHub
Actions workflow that reads the public heartbeat endpoints of the
company's two Cloudflare watchers and checks the main public
surfaces, reporting home through an OIDC-signed webhook. No
secrets live in this repository.*

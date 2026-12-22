# Agente de reservas para un hotel con n8n y un modelo local

Asistente conversacional que atiende consultas de un hotel ficticio, el **Hotel Mirador del Lago**. Consulta la disponibilidad real y las políticas del hotel en tablas de datos, cotiza estadías completas con un cálculo hecho en código, y registra a los clientes interesados en HubSpot, después de validar su email. Todo corre en la propia PC: n8n en Docker y el modelo de lenguaje en Ollama, sin servicios de IA pagos.

> Proyecto de portfolio. Los datos del hotel son inventados. Esta es la **Etapa 1** (agente con herramientas); la Etapa 2 agrega robustez de nivel producción (ver [Mejoras futuras](#mejoras-futuras)).

![Workflow del agente](docs/img/workflow-agente.png)

---

## Índice

- [Problema que resuelve](#problema-que-resuelve)
- [Objetivo](#objetivo)
- [Tecnologías](#tecnologías)
- [Arquitectura](#arquitectura)
- [Cómo funciona, nodo por nodo](#cómo-funciona-nodo-por-nodo)
- [Ejemplos de entrada y salida](#ejemplos-de-entrada-y-salida)
- [Instalación y configuración](#instalación-y-configuración)
- [Pruebas realizadas](#pruebas-realizadas)
- [Experimento: ¿cuánto importa la descripción de una herramienta?](#experimento-cuánto-importa-la-descripción-de-una-herramienta)
- [Limitaciones conocidas](#limitaciones-conocidas)
- [Mejoras futuras](#mejoras-futuras)
- [Estructura del repositorio](#estructura-del-repositorio)

---

## Problema que resuelve

Un hotel chico recibe todo el día las mismas preguntas: si hay lugar tal fecha, cuánto sale una habitación, a qué hora es el check-in. Responderlas a mano lleva tiempo, y fuera del horario de recepción las consultas quedan sin respuesta. Encima, cuando alguien quiere reservar, sus datos suelen quedar perdidos en un chat en lugar de cargarse en el sistema de clientes.

## Objetivo

- Responder consultas frecuentes las 24 horas con información **real**: la disponibilidad sale de una tabla, nunca se inventa.
- Cuando el cliente quiere reservar, pedirle nombre y email y **registrarlo como lead en HubSpot** para que recepción lo contacte.
- **No registrar datos basura**: el email se valida antes de llegar al CRM y los errores del CRM se manejan sin cortar la conversación.
- Funcionar con un **modelo local** (sin costo por uso y sin enviar datos de clientes a terceros).

## Tecnologías

| Herramienta | Para qué se usa |
|---|---|
| **n8n** (self-hosted, Docker) | Orquesta todo: chat, agente, herramientas y sub-workflow |
| **Ollama** + **Llama 3.2 3B** | Modelo de lenguaje local que razona y decide qué herramienta usar |
| **n8n Data Tables** | Base de datos interna con habitaciones, disponibilidad y políticas del hotel |
| **HubSpot CRM** (plan gratuito) | Registro de los clientes interesados (contactos como *lead*) |
| **Docker Desktop** | Ejecución de n8n en Windows |

## Arquitectura

El sistema se divide en **tres workflows**:

1. **Agente de consultas - Etapa 1**: recibe el mensaje, mantiene la conversación y decide qué hacer.
2. **Sub - Registrar interesado validado**: valida el email y crea o actualiza el contacto en HubSpot. Está separado para que la validación no dependa del modelo: el modelo puede equivocarse, el código no.
3. **Sub - Cotizar estadía**: revisa la disponibilidad noche por noche y calcula el total de una estadía en un nodo de código. El modelo solo le pasa el tipo de habitación y las fechas.

```mermaid
flowchart LR
    U([Cliente]) -->|mensaje| CT[Recibir consulta del chat]
    CT --> AG{{Agente de atención}}
    LLM[Modelo local Llama<br/>Ollama · llama3.2:3b] -.modelo.-> AG
    MEM[Memoria de la conversación<br/>últimos 5 intercambios] -.memoria.-> AG
    AG -.herramienta.-> DT[Consultar disponibilidad<br/>Data Table: Disponibilidad]
    AG -.herramienta.-> POL[Consultar politicas<br/>Data Table: politicas_hotel]
    AG -.herramienta.-> COT[Cotizar estadía<br/>llama al sub-workflow]
    AG -.herramienta.-> SUB[Registrar interesado en HubSpot<br/>llama al sub-workflow]
    AG --> FIN[Elegir respuesta final]
    FIN -->|respuesta| U

    subgraph Sub-workflow: Cotizar estadía
        PC[Recibir pedido de cotización] --> LH[Leer habitaciones] --> LD[Leer disponibilidad] --> CC[Calcular cotización<br/>Code]
    end
    COT --> PC

    subgraph Sub-workflow: Registrar interesado validado
        IN[Recibir datos del agente] --> VAL{Validar email}
        VAL -->|válido| HS[Crear contacto en HubSpot<br/>upsert por email · 3 reintentos]
        VAL -->|inválido| NR[Respuesta no registrado]
        HS -->|éxito| R[Respuesta registrado]
        HS -->|error| ER[Respuesta error al guardar]
    end
    SUB --> IN
```

### Decisiones de diseño

- **Validación fuera del modelo.** En las primeras pruebas el modelo llamaba a HubSpot con campos vacíos o con textos como "(inicialmente no proporcionado)". En vez de pelear con el prompt, se movió la validación a un sub-workflow con reglas fijas.
- **El email tiene que aparecer en el mensaje del cliente.** Además de chequear el formato, el sub-workflow verifica que el email esté escrito en el mensaje original. Así el modelo no puede inventar un email que el cliente nunca dio. El mensaje original se pasa con una expresión fija, no con un valor que decida el modelo.
- **El modelo no hace cuentas.** Para cotizar, el modelo solo extrae el tipo de habitación y las fechas de llegada y salida. Las noches, la disponibilidad de cada noche y el total se calculan en el nodo *Calcular cotización*. Primero se le pedía al modelo la cantidad de noches, pero contaba mal (del 7 al 9 decía 3) y a veces la mandaba como texto; pedir la fecha de salida lo resolvió.
- **Fechas tolerantes.** El modelo no siempre convierte "del 7 al 9 de enero" a `AAAA-MM-DD`; a veces copia la frase tal cual. El código entiende los dos formatos, así que la cotización no depende de que el modelo formatee bien.
- **La respuesta final no pasa por el modelo.** Con la cotización correcta en la mano, el modelo de 3B a veces respondía otra cosa (el nombre de una herramienta, o "hay lugar" cuando el resultado decía que no). Por eso el agente devuelve sus pasos intermedios y el nodo *Elegir respuesta final* responde con el texto exacto de la herramienta cuando esta devuelve un campo `resultado`.
- **Respuestas listas para repetir.** El sub-workflow no devuelve solo "REGISTRADO" sino la frase exacta para el cliente. Un modelo de 3B copia mucho mejor de lo que redacta.
- **Upsert en lugar de crear.** HubSpot usa el email como clave: si el cliente ya existe, se actualiza y no se duplica.
- **Políticas fuera del prompt.** Check-in, desayuno, cancelación y mascotas viven en la tabla `politicas_hotel` y el agente las lee con una herramienta de solo lectura. Para cambiar una regla se edita la tabla, sin tocar el workflow. La herramienta no tiene filtros: devuelve las pocas filas que hay y el modelo elige la que corresponde, así no falla si el cliente dice "perro" en lugar de "mascotas".
- **Fecha como texto.** La columna `fecha` es de tipo texto (`AAAA-MM-DD`) para evitar corrimientos por zona horaria al comparar fechas.

## Cómo funciona, nodo por nodo

### Workflow principal: `Agente de consultas - Etapa 1`

| Nodo | Tipo en n8n | Recibe | Devuelve | Por qué está |
|---|---|---|---|---|
| **Recibir consulta del chat** | Chat Trigger | El mensaje que escribe el cliente | `chatInput` (texto) y `sessionId` (identifica la conversación) | Es la puerta de entrada |
| **Agente de atención** | AI Agent | `chatInput` + mensaje de sistema | El texto de respuesta | Decide si responde directo o si usa una herramienta |
| **Modelo local Llama** | Ollama Chat Model | El contexto armado por el agente | El razonamiento y las llamadas a herramientas | Es el "cerebro"; corre en `host.docker.internal:11434` |
| **Memoria de la conversación** | Simple Memory | `sessionId` | Los últimos 5 intercambios | Permite que el cliente diga "sí, esa" o "mi email es…" sin repetir todo |
| **Consultar disponibilidad** | Data Table Tool (Get) | `fecha` en `AAAA-MM-DD`, completada por el modelo | Una fila por tipo de habitación con `libres` | Da disponibilidad real |
| **Consultar politicas** | Data Table Tool (Get, Return All) | Nada: no tiene filtros | Las filas de `politicas_hotel` (`tema`, `detalle`, `palabras_clave`) | Da las reglas del hotel sin tenerlas escritas en el prompt |
| **Cotizar estadía** | Call n8n Workflow Tool | `tipo_habitacion`, `fecha_entrada` y `fecha_salida`, completados por el modelo | El campo `resultado` con la cotización o el motivo por el que no se puede | Cotiza sin que el modelo haga cuentas |
| **Elegir respuesta final** | Code | La respuesta del agente y sus pasos intermedios | `output`: el `resultado` de la última herramienta si lo hay; si no, la respuesta del modelo | Evita que el modelo reescriba una cotización |
| **Registrar interesado en HubSpot** | Call n8n Workflow Tool | `email` y `nombre` (del modelo) + `mensaje_cliente` (fijo) | El campo `resultado` con la frase para el cliente | Delega el registro en el sub-workflow |

El **mensaje de sistema** define el tono (español rioplatense, 1 a 3 oraciones), los precios y siete reglas, por ejemplo: "nunca inventes disponibilidad", "solo hay datos del 1 al 14 de enero de 2027" y "vos no podés confirmar reservas".

### Sub-workflow: `Sub - Registrar interesado validado`

![Sub-workflow](docs/img/workflow-sub.png)

| Nodo | Qué hace |
|---|---|
| **Recibir datos del agente** | Recibe `email`, `nombre` y `mensaje_cliente` |
| **Validar email** | Pasa solo si el email cumple `^[^\s@]+@[^\s@]+\.[^\s@]+$` **y** aparece en el mensaje del cliente |
| **Crear contacto en HubSpot** | *Create or Update* de un contacto. Reintenta 3 veces y, si igual falla, sale por la rama **Error** en lugar de detener todo |
| **Respuesta registrado** | `"¡Listo! Ya te anoté. Recepción te va a escribir por email para confirmar la reserva."` |
| **Respuesta no registrado** | `"Para anotarte necesito tu nombre y tu email. ¿Me los escribís?"` |
| **Respuesta error al guardar** | `"No pude registrar tus datos. Revisá que tu email esté bien escrito y mandamelo de nuevo…"` |

### Sub-workflow: `Sub - Cotizar estadía`

| Nodo | Qué hace |
|---|---|
| **Recibir pedido de cotización** | Recibe `tipo_habitacion`, `fecha_entrada` y `fecha_salida` (texto) |
| **Leer habitaciones** | Lee la tabla `Habitaciones` completa para obtener el precio |
| **Leer disponibilidad** | Lee la tabla `Disponibilidad` completa. Tiene activado *Execute Once*: sin eso se ejecutaría una vez por cada habitación leída antes |
| **Calcular cotización** | Valida los datos (fechas inexistentes, salida antes de la llegada, más de 14 noches, tipo desconocido), revisa cada noche y calcula el total. Devuelve `ok` y `resultado` |

Ejemplos de `resultado`:

| Entrada | `resultado` |
|---|---|
| Doble, 2027-01-05 → 2027-01-08 | "La Doble del 5 de enero al 8 de enero (3 noches) sale USD 270 en total (USD 90 por noche)." |
| Suite, 2027-01-07 → 2027-01-09 | "No hay Suite libre la noche del 8 de enero." |
| Simple, 2027-01-13 → 2027-01-16 | "Todavía no tengo disponibilidad cargada para la noche del 15 de enero." |
| Presidencial | "Tenemos habitaciones Simple, Doble, Triple y Suite. ¿Cuál te interesa?" |

## Ejemplos de entrada y salida

**Consulta de disponibilidad.** En los datos, el 8 de enero hay Simple y Doble libres, y Triple y Suite en 0:

```text
Cliente: Hola, ¿hay lugar para el 8 de enero?
Agente:  Para el 8 de enero tenemos Simple (USD 60) y Doble (USD 90). ¿Cuál te interesa?
```

Lo que recibe el agente desde la herramienta:

```json
[
  { "fecha": "2027-01-08", "tipo": "Simple", "libres": 1 },
  { "fecha": "2027-01-08", "tipo": "Doble",  "libres": 1 },
  { "fecha": "2027-01-08", "tipo": "Triple", "libres": 0 },
  { "fecha": "2027-01-08", "tipo": "Suite",  "libres": 0 }
]
```

**Pedido de reserva con email incompleto.** No se crea nada en HubSpot:

```text
Cliente: Quiero reservar la suite para el 9 de enero. Me llamo Ana y mi email es ana@
Agente:  Para anotarte necesito tu nombre y tu email. ¿Me los escribís?
Cliente: Perdón, mi email es ana.prueba@example.com
Agente:  ¡Listo! Ya te anoté. Recepción te va a escribir por email para confirmar la reserva.
```

Datos que recibe el sub-workflow:

```json
{
  "email": "ana.prueba@example.com",
  "nombre": "Ana",
  "mensaje_cliente": "Perdón, mi email es ana.prueba@example.com"
}
```

**Fecha fuera de rango:**

```text
Cliente: ¿Tienen lugar el 31 de febrero?
Agente:  Todavía no tengo disponibilidad cargada para ese día. ...
```

![Conversación de ejemplo](docs/img/chat-ejemplo.png)

*El 9 de enero solo queda una Suite libre. En el panel de logs se ve que el agente consultó la tabla antes de responder.*

## Instalación y configuración

### Requisitos

- Docker Desktop
- Ollama
- Una cuenta gratuita de HubSpot
- Unos 8 GB de RAM libres. Funciona sin placa de video, pero lento (ver [Limitaciones](#limitaciones-conocidas)).

### 1. Levantar n8n

```bash
docker run -d --name n8n -p 5678:5678 -v n8n_data:/home/node/.n8n n8nio/n8n:latest
```

Abrí `http://localhost:5678` y creá el usuario dueño.

### 2. Instalar el modelo

```bash
ollama pull llama3.2:3b
```

### 3. Crear las tablas de datos

En n8n: **Overview → Data tables → Create → Import CSV**.

| Tabla | Archivo | Atención |
|---|---|---|
| `Habitaciones` | `data/habitaciones.csv` | La usa *Cotizar estadía* para el precio por noche |
| `Disponibilidad` | `data/disponibilidad.csv` | Al importar, poné la columna `fecha` como **String**, no Datetime |
| `politicas_hotel` | `data/politicas.csv` | Las tres columnas son texto |

### 4. Crear las credenciales

Las credenciales viven en n8n, no en los workflows; los JSON de este repo no contienen claves.

- **Ollama**: Base URL `http://host.docker.internal:11434`. Desde adentro del contenedor, `localhost` apunta al contenedor y no a tu PC.
- **HubSpot**: credencial de tipo **HubSpot App Token**, con el token de una *app privada* de tu cuenta que tenga permisos de lectura y escritura de contactos. El token queda guardado en n8n; nunca lo pegues en un nodo ni lo subas al repo.

### 5. Importar los workflows

1. Importá primero `workflows/sub-registrar-interesado-validado.json` (**Workflows → Import from file**). Elegí tu credencial de HubSpot en el nodo **Crear contacto en HubSpot** y **publicá** el workflow: un sub-workflow sin publicar no se puede llamar.
2. Importá `workflows/sub-cotizar-estadia.json`, elegí las tablas `Habitaciones` y `Disponibilidad` en sus dos nodos de lectura y **publicalo**.
3. Importá `workflows/agente-consultas-etapa-1.json`. Asigná la credencial de Ollama y, en **Consultar disponibilidad**, elegí la tabla `Disponibilidad`, y en **Consultar politicas**, la tabla `politicas_hotel`. En **Registrar interesado en HubSpot** y en **Cotizar estadía**, elegí los sub-workflows de los pasos anteriores.
4. Abrí el chat del workflow (**Open chat**) y escribí una consulta.

## Pruebas realizadas

| Caso | Resultado esperado | Resultado |
|---|---|---|
| Consulta con disponibilidad parcial (8 de enero) | Nombra solo los tipos libres | ✅ |
| Hotel completo (2 de enero) | Dice que no hay disponibilidad | ✅ |
| Fecha sin datos (20 de febrero, 31 de febrero) | No inventa | ✅ |
| Quiere reservar sin dar datos | Pide nombre y email, no registra | ✅ |
| Email incompleto (`ana@`) | Rama *no registrado* | ✅ |
| Email que pasa la regex pero HubSpot rechaza (`...@example..com`) | Rama *Error*, sin cortar el flujo | ✅ |
| Email correcto | Contacto creado como *lead* | ✅ |
| Mismo email dos veces | `isNew: false`, mismo ID, sin duplicado | ✅ |
| "doble del 5 al 8 de enero" | Usa *Cotizar estadía* y responde USD 270 | ✅ (con *Elegir respuesta final*; sin ese nodo, el modelo respondía "Consultar políticas") |
| "Quiero una Doble del 5 al 8 de enero, ¿cuánto sale?" | USD 270 | ✅ |
| "¿Cuánto sale la Suite del 7 al 9 de enero?" | Dice que no hay lugar la noche del 8 | ✅ 2 de 3: una vez el modelo escribió la llamada a la herramienta como texto en lugar de ejecutarla |
| Sub-workflow solo: 7 casos (normal, minúsculas, noche sin lugar, fuera de rango, 31 de febrero, tipo inválido, 0 noches) | Frase correcta en cada caso | ✅ 7 de 7 |
| ¿A qué hora es el check-in? | Usa *Consultar politicas* y responde 14:00 | ✅ |
| ¿Hasta qué hora es el desayuno? | Usa *Consultar politicas* y responde 10:00 | ✅ |
| ¿Hay lugar para el 8 de enero? | Usa *Consultar disponibilidad*, no la de políticas | ✅ |
| ¿Aceptan perros? (3 veces, sesión nueva cada vez) | Usa *Consultar politicas* y responde que no | ✅ 3 de 3 |
| ¿Tienen pileta? (dato inexistente) | Dice que no tiene ese dato | ⚠️ Afirmó que no hay pileta |

## Experimento: ¿cuánto importa la descripción de una herramienta?

El modelo decide qué herramienta usar leyendo su nombre y su descripción. Para medir cuánto pesa cada uno, se corrieron dos preguntas, 3 veces cada una y con una sesión de chat nueva en cada corrida, sobre tres versiones del agente. Entre versiones solo cambia lo indicado; el modelo, el prompt y las preguntas son los mismos.

- **P1:** "¿A qué hora puedo hacer el check-in?" → debe usar *Consultar politicas*
- **P2:** "¿Hay lugar para el 9 de enero?" → debe usar *Consultar disponibilidad*

| Versión | Nombres de los nodos | Descripción de las herramientas | P1: herramienta correcta | P2: herramienta correcta |
|---|---|---|---|---|
| A. Original | Descriptivos | Precisa | 3/3 | 3/3 |
| B. Nombres vagos | "Consultar datos" y "Consultar datos1" | Precisa | 3/3 | 3/3 |
| C. Descripción vaga | Descriptivos | "Consulta datos" en las dos | 3/3 | 3/3 |

La herramienta elegida se sacó de los logs de cada ejecución, no de la respuesta.

**Conclusión.** En este agente, el modelo eligió bien en las 18 corridas: alcanza con que el nombre **o** la descripción sean claros. Hay una razón concreta: el mensaje de sistema nombra cada herramienta y dice cuándo usarla ("Para saber si hay lugar, usá SIEMPRE la herramienta *Consultar disponibilidad*"). Esa instrucción compensa una descripción vaga. En la versión B el prompt nombraba herramientas que no existían con ese nombre, y aun así la descripción alcanzó para elegir bien. Por eso conviene tener los dos claros: si mañana se saca la regla del prompt, la descripción sigue guiando al modelo.

**Lo que sí falló fue leer el resultado.** En P2 la herramienta devolvió siempre lo correcto (solo la Suite libre), pero el modelo respondió bien solo 1 de 3 veces en la versión A y 2 de 3 en la C: a veces agregó una Simple que no estaba libre o dijo que no había lugar. Elegir bien la herramienta no garantiza una buena respuesta; ese problema se ataca en el ejercicio siguiente, donde el cálculo lo hace un nodo de código.

## Limitaciones conocidas

- **Velocidad.** En una PC sin placa de video, cada respuesta tarda entre 25 y 30 segundos, y la primera puede pasar del minuto mientras Ollama carga el modelo en memoria.
- **Un modelo de 3B tiene límites:**
  - A veces registra a un cliente sin consultar antes la disponibilidad de la fecha que pidió.
  - Si el email está mal, puede volver a pedir el nombre aunque ya lo tenga.
  - En el chat no detecta fechas imposibles como "31 de febrero"; las trata como fechas sin datos. La cotización sí las rechaza.
  - Con cuatro herramientas y un prompt más largo, a veces responde con el nombre de una herramienta ("Consultar políticas") o escribe la llamada a una herramienta como texto en vez de ejecutarla. *Elegir respuesta final* cubre las cotizaciones, pero no las respuestas que el modelo redacta solo: en la última prueba, "¿Aceptan perros?" volvió a fallar por este motivo. Es el principal argumento para probar un modelo más grande (ejercicio de comparación de modelos).
- **El año está fijo en 2027** cuando el cliente escribe la fecha en palabras, porque es el único año con datos cargados.
  - Puede invertir el sentido de un dato negativo corto. Con "No se aceptan mascotas." en la tabla, respondió que sí se aceptan. Se resolvió escribiendo el dato de forma explícita ("NO. El hotel no acepta mascotas de ningún tipo (ni perros ni gatos)."): después de eso respondió bien 3 de 3 veces.
  - Ante un dato que no existe, a veces responde que "no hay" en lugar de decir que no tiene la información.
  - Elige bien la herramienta pero a veces lee mal lo que devuelve: con solo la Suite libre, respondió que también había Simple (ver [Experimento](#experimento-cuánto-importa-la-descripción-de-una-herramienta)).
  - Con un modelo más grande (o uno en la nube) estos casos mejoran sin cambiar el workflow.
- **La regex es permisiva a propósito.** El validador final del email es HubSpot; por eso existe la rama de error.
- **Los reintentos se aplican a cualquier error**, incluso a los que no se resuelven solos, como un email inválido.
- **Memoria volátil.** *Simple Memory* se borra si se reinicia n8n.
- **Si Ollama está apagado**, el workflow falla. Todavía no hay un aviso al cliente ni al administrador.

## Mejoras futuras

Planificadas para la **Etapa 2**:

- Memoria persistente (por ejemplo Postgres) para no perder conversaciones al reiniciar.
- Validar la respuesta del modelo antes de enviarla: que no prometa reservas ni invente precios.
- *Error workflow* que avise al administrador si falla Ollama o HubSpot.
- Derivación a una persona cuando el cliente lo pida o el agente no sepa responder.
- Control de duplicados y de límite de mensajes por sesión.
- Registro de conversaciones para medir qué se pregunta más.

Otras ideas:

- Conectar un canal real (WhatsApp o Telegram).
- Descontar disponibilidad al confirmar una reserva.
- Crear un *deal* en HubSpot con la fecha y el tipo de habitación.

## Estructura del repositorio

```text
agente-reservas-hotel-n8n/
├── README.md
├── data/
│   ├── habitaciones.csv        # tipos, capacidad, precio y cantidad
│   ├── disponibilidad.csv      # habitaciones libres por día (1 al 14/01/2027)
│   └── politicas.csv           # check-in, desayuno, cancelación y mascotas
├── workflows/
│   ├── agente-consultas-etapa-1.json
│   ├── sub-registrar-interesado-validado.json
│   └── sub-cotizar-estadia.json
└── docs/
    └── img/                    # capturas del workflow y del chat
```

---

Hecho por **Lautaro Yael Bruneli** como proyecto de portfolio de automatización con n8n.

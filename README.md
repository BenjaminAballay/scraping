# Email Scraping & Validation API

API escalable para extraer y validar direcciones de correo electrónico de URLs.

## 🚀 Inicio Rápido

### Iniciar los servicios

```bash
cd /home/benjamin/Proyectos/scraping
docker compose up --build
```

### Acceder a la API

- **API**: http://localhost:8000
- **Documentación Interactiva**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/health

---

## 🔑 Autenticación

Todas las peticiones a `/api/*` requieren el header `X-API-Key`:

```
X-API-Key: dev-api-key-12345
```

---

## 📡 Endpoints

### 1. Extraer Emails de URLs

**POST** `/api/v1/extract`

```json
{
  "urls": ["https://example.com", "https://another-site.com"],
  "run_smtp_check": false
}
```

**Parámetros:**
- `urls` (array): Lista de URLs a scrapear (requerido)
- `run_smtp_check` (boolean): Validar emails via SMTP (opcional, default: false)

**Respuesta:**

```json
[
  {
    "task_id": "uuid-aqui",
    "status": "pending",
    "url": "https://example.com",
    "message": "Task created successfully"
  }
]
```

---

### 2. Ver Estado de Tarea

**GET** `/api/v1/results/{task_id}`

**Respuesta:**

```json
{
  "task_id": "uuid-aqui",
  "url": "https://example.com",
  "status": "completed",
  "total_found": 15,
  "total_valid": 12,
  "run_smtp_check": false,
  "error_message": null,
  "created_at": "2026-05-19T22:00:00",
  "updated_at": "2026-05-19T22:00:05"
}
```

---

### 3. Listar Emails

**GET** `/api/v1/emails`

**Parámetros query:**
- `page` (int): Página (default: 1)
- `page_size` (int): Items por página (default: 20, max: 100)
- `domain` (string): Filtrar por dominio
- `smtp_verified` (boolean): Filtrar por verificación SMTP

---

### 4. Listar Tareas

**GET** `/api/v1/tasks`

**Parámetros query:**
- `limit` (int): Cantidad de tareas (default: 10)
- `status` (string): Filtrar por estado (pending/processing/completed/failed)

---

## 💡 Ejemplo de Uso con cURL

```bash
# 1. Iniciar extracción (reemplazar URL)
curl -X POST "http://localhost:8000/api/v1/extract" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: dev-api-key-12345" \
  -d '{"urls": ["https://example.com"], "run_smtp_check": false}'

# 2. Verificar estado (reemplazar task_id)
curl -X GET "http://localhost:8000/api/v1/results/{task_id}" \
  -H "X-API-Key: dev-api-key-12345"

# 3. Listar emails extraídos
curl -X GET "http://localhost:8000/api/v1/emails" \
  -H "X-API-Key: dev-api-key-12345"
```

---

## ⚙️ Configuración

Variables de entorno en `.env`:

| Variable | Default | Descripción |
|----------|---------|-------------|
| `DATABASE_URL` | postgresql://... | Connection string de PostgreSQL |
| `REDIS_URL` | redis://... | URL de Redis |
| `API_KEY` | dev-api-key-12345 | Key para autenticación |
| `HTTP_TIMEOUT` | 10 | Timeout para requests HTTP (segundos) |
| `SMTP_TIMEOUT` | 5 | Timeout para validación SMTP (segundos) |
| `MAX_RETRIES` | 3 | Reintentos en validación SMTP |

---

## 🔄 Estados de Tarea

| Estado | Descripción |
|--------|-------------|
| `pending` | Tarea creada, esperando procesamiento |
| `processing` | Extracción en curso |
| `completed` | Extracción finalizada |
| `failed` | Error durante el procesamiento |

---

## 🛑 Rate Limiting

Límite: **10 peticiones por minuto** por IP.

---

## 🐛 Solución de Problemas

### Ver logs de la API
```bash
docker logs scraping_api
```

### Ver logs del Worker
```bash
docker logs scraping_worker
```

### Ver logs de PostgreSQL
```bash
docker logs scraping_postgres
```

### Ver logs de Redis
```bash
docker logs scraping_redis
```

### Reiniciar todo
```bash
docker compose restart
```

### Ver tareas de Celery pendientes
```bash
docker exec -it scraping_worker celery -A app.core.celery inspect active
```

---

## 📂 Estructura del Proyecto

```
scraping/
├── app/
│   ├── api/routers/     # Endpoints de la API
│   ├── core/            # Config y Celery
│   ├── models/          # Modelos SQLAlchemy
│   └── tasks/           # Tareas de scraping y validación
├── docker-compose.yml   # Servicios: API, Worker, Redis, PostgreSQL
└── requirements.txt     # Dependencias Python
```
# StudyFlow

Aplicación web para organizar el estudio universitario. Permite registrar materias, tareas, objetivos y sesiones de estudio, consultar el calendario y ver el progreso por materia. La vista de recomendaciones ordena lo que conviene estudiar según las fechas de entrega, las prioridades, los objetivos pendientes y las sesiones recientes.

Proyecto académico del curso Cloud Computing y Arquitectura Serverless de la Universidad El Bosque, grupo 6.

## Arquitectura

- **Interfaz.** HTML, CSS y JavaScript servidos desde un bucket privado de Amazon S3 mediante CloudFront. Amazon Cognito gestiona el registro, la confirmación por correo, el inicio de sesión y la recuperación de contraseña.
- **API.** API Gateway valida el token de Cognito y ejecuta funciones Lambda en Python 3.11. Las funciones usan el identificador `sub` del token para consultar o modificar los registros del usuario en DynamoDB. Las operaciones transaccionales protegen las relaciones entre las materias y sus tareas, objetivos y sesiones.
- **Eventos.** DynamoDB Streams activa una Lambda que publica cambios de tareas, objetivos y sesiones en SNS. SNS distribuye los eventos a colas SQS para que estadísticas y recordatorios se procesen por separado.
- **Recordatorios.** EventBridge Scheduler programa el aviso de una tarea para las 8 a. m., hora de Bogotá, del día anterior a la entrega. Una Lambda comprueba el estado vigente de la tarea antes de enviar el correo por Amazon SES. Los envíos se registran en DynamoDB para controlar duplicados.

El código de las funciones está en `backend/`, la interfaz en `frontend/`, la infraestructura en `infraestructura/` y las pruebas en `tests/`.

## Ejecutar las pruebas

Desde la raíz del repositorio en PowerShell, usa Python 3.11.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install boto3 pytest
.\.venv\Scripts\python.exe -m pytest -q
```

Las pruebas simulan los servicios de AWS para verificar autenticación, CRUD, integridad de datos, recomendaciones, rachas, estadísticas y recordatorios.

## Configurar un despliegue propio

La infraestructura requiere Terraform 1.5 o posterior y AWS CLI. `infraestructura/providers.tf` usa el perfil `studyflow-terraform` en `us-east-2`. Configura ese perfil con tu cuenta de AWS y reemplaza el correo de ejemplo por una identidad de SES verificada en esa región.

```powershell
terraform -chdir=infraestructura init
terraform -chdir=infraestructura plan -var 'studyflow_ses_remitente=correo-verificado@example.com' -out=studyflow.tfplan
terraform -chdir=infraestructura apply studyflow.tfplan
```

Crea `frontend/js/config.js` desde la plantilla y consulta la URL de API Gateway y el ID del cliente de Cognito.

```powershell
Copy-Item frontend/js/config.example.js frontend/js/config.js
terraform -chdir=infraestructura output -raw api_url
terraform -chdir=infraestructura output -raw cognito_client_id
```

Pon las dos salidas en `apiUrl` y `clientId` de `config.js`. Para publicar la interfaz, sincroniza los archivos con el bucket creado por Terraform y abre la URL de CloudFront.

```powershell
$studyflowBucket = terraform -chdir=infraestructura output -raw frontend_bucket
aws s3 sync frontend "s3://$studyflowBucket" --exclude 'js/config.example.js' --profile studyflow-terraform
terraform -chdir=infraestructura output -raw frontend_url
```

Para probar la interfaz desde el equipo con una API desplegada, ejecuta `py -3.11 -m http.server 8000 --directory frontend` y abre `http://localhost:8000`.

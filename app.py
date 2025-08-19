from flask import Flask, request, jsonify 
from flask import Flask, render_template
from flask_cors import CORS
import firebase_admin
from firebase_admin import credentials, db
import logging
import base64
from datetime import datetime
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase  # Importación para adjuntar archivos
from email import encoders  # Importación para codificar el archivo adjunto
from PyPDF2 import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Paragraph  # Para crear párrafos con ajuste de texto
from reportlab.lib.styles import getSampleStyleSheet  # Para obtener estilos predefinidos
from reportlab.lib.units import mm  # Opcional, si usas unidades (por ejemplo, mm)
import io
from historial import historial_bp, registrar_en_historial
import pytz
from datetime import datetime, timezone

def get_local_time():
    """Obtiene la fecha y hora actual en la zona horaria de Panamá."""
    
    panama_tz = pytz.timezone('America/Panama')
    return datetime.now(panama_tz)

# Inicializa la aplicación Flask


# Configuración del logger
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Configuración detallada de CORS para permitir todas las orígenes y métodos
CORS(app, resources={r"/*": {"origins": "*"}}, supports_credentials=True)

# Inicialización de Firebase
try:
    cred = credentials.Certificate('argotesia-admin-firebase-adminsdk-uf9iu-640858055e.json')
    firebase_admin.initialize_app(cred, {
        'databaseURL': 'https://argotesia-admin-odont-desarrollo.firebaseio.com/'
    })
    logger.info("Firebase inicializado correctamente.")
except Exception as e:
    logger.error(f"Error al inicializar Firebase: {e}", exc_info=True)
    exit(1)


app.register_blueprint(historial_bp, url_prefix='/api/historial')

@app.route('/')
def home():
    return render_template('index.html')
    
@app.route('/vista-nueva') # Puedes usar '/test', '/v2', o lo que quieras
def nueva_vista_test():
    # Esta función ahora sirve tu nuevo diseño
    # Toda la lógica de sesión, etc., funcionará igual aquí
    return render_template('index2.html')    


# Función para generar número de recibo global de manera segura utilizando transacciones
def generar_numero_recibo_global():
    try:
        ref_config = db.reference('configuracion/ultimo_numero_recibo')
        ref_pagos = db.reference('miembros')

        def incrementa_numero_recibo(ultimo_numero):
            if ultimo_numero is None:
                return 140  # Establece el número inicial según lo requerido
            else:
                return ultimo_numero + 1

        while True:
            nuevo_numero = ref_config.transaction(incrementa_numero_recibo)

            # Verificar en la base de datos si el número ya existe en algún pago
            existe_numero = False
            miembros = ref_pagos.get()
            
            if miembros:
                for key, miembro in miembros.items():
                    pagos = miembro.get("Pagos", {})
                    if str(nuevo_numero) in pagos:
                        existe_numero = True
                        break

            # Si el número NO existe en los pagos, lo retornamos
            if not existe_numero:
                return nuevo_numero

    except Exception as e:
        logger.error(f"Error al generar número de recibo global: {e}", exc_info=True)
        return None

def rellenar_plantilla_pdf(ruta_plantilla, detalles_pago, deudas_pendientes, ruta_salida):
    print("===> Entré a rellenar_plantilla_pdf <===")
    print("detalles_pago completo:", detalles_pago, flush=True)
    try:
        # Leer la plantilla PDF
        reader = PdfReader(ruta_plantilla)
        writer = PdfWriter()
        packet = io.BytesIO()
        can = canvas.Canvas(packet, pagesize=letter)
        
        # Obtener estilos para el Paragraph
        styles = getSampleStyleSheet()
        styleN = styles['Normal']
        
        # Combinar Nombre Completo y Empresa si la empresa existe
        nombre_completo = detalles_pago.get('NombreMiembro', 'Estimado Miembro')
        empresa = detalles_pago.get('Empresa', '')
        if empresa and empresa.strip():  # Verificar que la empresa no esté vacía
            nombre_miembro = f"{nombre_completo}/{empresa}"
        else:
            nombre_miembro = nombre_completo
        
        x_pos = 300  # Ajusta según tus necesidades
        y_pos = 500  # Ajusta según tus necesidades
        
        # Escribir el bloque de información de pago:
        can.drawString(x_pos, y_pos, f"Nombre: {nombre_miembro}")
        y_pos -= 20
        
        can.drawString(x_pos, y_pos, f"Recibo: {detalles_pago['NumeroRecibo']}")
        y_pos -= 20  
        
        # Mostrar sólo la fecha (sin la hora)
        can.drawString(x_pos, y_pos, f"Fecha: {detalles_pago['Fecha'][:10]}")
        y_pos -= 20
        
        monto = float(detalles_pago['Monto'])
        can.drawString(x_pos, y_pos, f"Monto: ${monto:.2f}")
        y_pos -= 20
        
        # Crear Paragraph para el Concepto (por si es muy largo)
        concepto_text = f"Concepto: {detalles_pago['ConceptoPago']}"
        p_concepto = Paragraph(concepto_text, styleN)
        
        max_width = 80 * mm  # Ajusta el ancho máximo según tu plantilla
        w_concepto, h_concepto = p_concepto.wrap(max_width, 100)
        p_concepto.drawOn(can, x_pos, y_pos - h_concepto + 10)
        y_pos -= (h_concepto + 10)
        
        # Forma de pago
        forma_pago = detalles_pago.get('FormaPago', 'No especificada')
        can.drawString(x_pos, y_pos, f"Forma de Pago: {forma_pago}")
        y_pos -= 20
        
        # Crear Paragraph para la Descripción
        descripcion_text = f"Descripción: {detalles_pago.get('DescripcionPago', '')}"
        p_descripcion = Paragraph(descripcion_text, styleN)
        w_desc, h_desc = p_descripcion.wrap(max_width, 100)
        p_descripcion.drawOn(can, x_pos, y_pos - h_desc + 10)
        y_pos -= (h_desc + 10)
        
        # Guardar el contenido en el PDF
        can.save()
        packet.seek(0)
        overlay_pdf = PdfReader(packet)
        
        page = reader.pages[0]
        page.merge_page(overlay_pdf.pages[0])
        writer.add_page(page)
        
        with open(ruta_salida, "wb") as outputStream:
            writer.write(outputStream)
        
        print(f"PDF generado exitosamente en: {ruta_salida}")
    
    except Exception as e:
        print(f"Error al generar el PDF: {e}")
        
# Función para enviar correos electrónicos
def enviar_correo_con_pdf(email_destino, asunto, cuerpo, ruta_pdf):
    msg = MIMEMultipart()
    msg['From'] = "sporecibos@argotes.com"
    msg['To'] = email_destino
    msg['Subject'] = asunto
    msg.attach(MIMEText(cuerpo, 'plain'))

    # Adjuntar PDF
    with open(ruta_pdf, "rb") as archivo_pdf:
        adjunto = MIMEBase('application', 'octet-stream')
        adjunto.set_payload(archivo_pdf.read())
        encoders.encode_base64(adjunto)
        adjunto.add_header('Content-Disposition', f'attachment; filename=recibo.pdf')
        msg.attach(adjunto)

    with smtplib.SMTP_SSL("smtp.titan.email", 465) as server:
        server.login("sporecibos@argotes.com", "123R@mbo456")
        server.sendmail(msg['From'], msg['To'], msg.as_string())
# backend_part2.py

# Ruta para agregar un nuevo usuario (miembro, estudiante, proveedor)
import re

# -----------------------------------------------------------------------------
# Helper functions for handling names
#
# The application now stores the user's names in separate fields (NOMBRES
# and APELLIDOS) while keeping the full name as a derived field
# 'NOMBRE COMPLETO'.  These helpers centralize construction and splitting of
# full names and are used throughout the endpoints.  If a document still
# uses the old 'NOMBRE COMPLETO' field, these helpers will handle the
# conversion so legacy data continues to work.

def construir_nombre_completo(nombres: str, apellidos: str) -> str:
    """Construye el nombre completo a partir de nombres y apellidos.

    Se asegura de que los valores no tengan espacios extra y retorna
    únicamente la parte disponible si alguno de los campos está vacío.
    """
    nombres = (nombres or '').strip()
    apellidos = (apellidos or '').strip()
    if nombres and apellidos:
        return f"{nombres} {apellidos}"
    return nombres or apellidos


def split_nombre_completo(nombre_completo: str):
    """Divide un nombre completo en (nombres, apellidos).

    La heurística utilizada es tomar la última palabra como apellido y el
    resto como nombres.  Si sólo hay una palabra se considera que es
    el nombre y los apellidos quedan vacíos.  Esta función se usa
    principalmente para migrar registros antiguos que sólo tienen
    'NOMBRE COMPLETO'.
    """
    nombre_completo = (nombre_completo or '').strip()
    if not nombre_completo:
        return '', ''
    parts = nombre_completo.split()
    if len(parts) == 1:
        return parts[0], ''
    # Tomar la última palabra como apellido y el resto como nombres
    apellidos = parts[-1]
    nombres = ' '.join(parts[:-1])
    return nombres, apellidos


def get_full_name_from_doc(doc: dict) -> str:
    """Obtiene el nombre completo de un documento de miembro.

    Si existen los campos NOMBRES y APELLIDOS se utilizan para construir
    el nombre completo.  De lo contrario se regresa el campo 'NOMBRE COMPLETO'
    tal cual está almacenado.  Se maneja compatibilidad con distintas
    capitalizaciones (e.g. 'Nombre Completo').
    """
    if not doc:
        return ''
    nombres = doc.get('NOMBRES') or doc.get('Nombres') or doc.get('nombres')
    apellidos = doc.get('APELLIDOS') or doc.get('Apellidos') or doc.get('apellidos')
    # Si tenemos nombres y apellidos almacenados, construir a partir de ellos
    if nombres or apellidos:
        full_name = construir_nombre_completo(nombres or '', apellidos or '')
        if full_name:
            return full_name
    # De lo contrario, recuperar el campo histórico 'NOMBRE COMPLETO'
    return doc.get('NOMBRE COMPLETO') or doc.get('Nombre Completo') or ''

# Función para generar la clave NOMBRE_APELLIDO en mayúsculas
def generar_llave_nombre(nombre_completo):
    """
    Genera una llave basada en el nombre completo del usuario.
    Convierte el nombre completo a mayúsculas y reemplaza los espacios por guiones bajos.
    """
    llave = re.sub(r'\s+', '_', nombre_completo.strip())  # Reemplaza espacios con guión bajo
    return llave.upper()  # Convierte a mayúsculas

@app.route('/editar_usuario', methods=['POST'])
def editar_usuario():
    """
    Crea o actualiza un usuario (miembro/proveedor/estudiante).

    Ahora el endpoint acepta los campos 'nombres' y 'apellidos' de forma
    explícita.  Si todavía se recibe 'nombre_completo' desde un cliente
    antiguo se divide automáticamente.  El campo derivado
    'NOMBRE COMPLETO' se almacena basado en 'nombres' y 'apellidos'.
    """
    try:
        data = request.get_json() or {}
        user_id = (data.get('user_id') or '').strip()

        # Leer categoría y status según la nueva convención
        categoria = data.get('categoria')
        status = (data.get('status') or '').strip()

        # Recibir nombres y apellidos explicitamente o derivar de nombre_completo
        nombres = data.get('nombres')  # Puede ser None
        apellidos = data.get('apellidos')  # Puede ser None
        nombre_completo_recibido = data.get('nombre_completo')

        # Si no se pasan nombres/apellidos pero existe nombre_completo, dividirlo
        if (not nombres or not apellidos) and nombre_completo_recibido:
            split_nombres, split_apellidos = split_nombre_completo(nombre_completo_recibido)
            if not nombres:
                nombres = split_nombres
            if not apellidos:
                apellidos = split_apellidos

        # Construir nombre completo a partir de nombres y apellidos
        nombre_completo = construir_nombre_completo(nombres or '', apellidos or '')

        email = data.get('email')
        telefono = data.get('telefono')
        anio_ingreso = data.get('anio_ingreso', '')
        empresa = data.get('empresa', '')
        fecha_status = (data.get('fecha_status') or '').strip()

        # Validaciones mínimas
        if not user_id:  # Modo CREAR
            if not (categoria and nombres and apellidos and email and telefono):
                return jsonify({'message': 'Faltan detalles. Proporcione categoría, nombres, apellidos, email y teléfono.'}), 400
        else:  # Modo EDITAR
            if not (nombres and apellidos and email and telefono):
                return jsonify({'message': 'Faltan detalles. Proporcione nombres, apellidos, email y teléfono.'}), 400

        # Generar la llave del usuario si no se recibe user_id
        llave_usuario = user_id if user_id else generar_llave_nombre(nombre_completo)
        ref_usuarios = db.reference(f'miembros/{llave_usuario}')
        usuario_actual = ref_usuarios.get()

        # Si estamos editando y no se envía la categoría, conservar la existente
        if usuario_actual and user_id and not categoria:
            categoria = usuario_actual.get('CATEGORIA')

        # Preparar datos para actualizar; solo incluir valores no vacíos
        usuario_data = {
            'NOMBRE COMPLETO': nombre_completo,
            'NOMBRES': nombres,
            'APELLIDOS': apellidos,
            'EMPRESA': empresa,
            'EMAIL': email,
            'TELEFONO': telefono,
            'INGRESO': anio_ingreso,
            'CATEGORIA': categoria,
            'STATUS': status,
            'FECHA ESTATUS': fecha_status
        }
        usuario_data_limpio = {k: v for k, v in usuario_data.items() if v}

        # Para nuevos usuarios sin status explícito, asignar ACTIVO
        if not usuario_actual and not status:
            usuario_data_limpio['STATUS'] = 'ACTIVO'

        # Ejecutar la actualización en Firebase
        ref_usuarios.update(usuario_data_limpio)

        accion = 'actualizado' if usuario_actual else 'agregado'
        logger.info(f"Usuario {accion} correctamente: {nombre_completo} con llave {llave_usuario}")
        return jsonify({'message': f"Usuario {accion} correctamente."}), 201

    except Exception as e:
        logger.error(f"Error al procesar usuario: {e}", exc_info=True)
        return jsonify({'error': 'Error al procesar usuario.'}), 500
        
# Ruta para consultar miembros
@app.route('/consultar', methods=['POST'])
def consultar():
    try:
        data = request.get_json()
        if not data:
            logger.error("Solicitud sin datos JSON recibidos.")
            return jsonify({'error': 'No se recibió una solicitud válida.'}), 400

        consulta = data.get('consulta', '').strip()
        consulta = ' '.join(consulta.lower().split())  # Normalizar la consulta
        logger.info(f"Consulta recibida: {consulta}")

        if not consulta:
            logger.warning("Consulta vacía recibida.")
            return jsonify({'message': 'No se recibió una consulta válida.'}), 400

        if consulta.startswith('buscar '):
            partes = consulta.split(' ', 1)
            nombre_a_buscar = partes[1].strip() if len(partes) > 1 else ''
            if not nombre_a_buscar:
                return jsonify({'message': 'No se proporcionó un nombre para buscar.'}), 400

            ref = db.reference('miembros')
            miembros = ref.get()
            logger.info("Datos recuperados de Firebase para búsqueda específica.")

            if not miembros:
                logger.warning("No se encontraron miembros en la base de datos.")
                return jsonify({'message': 'No se encontraron miembros en la base de datos.'}), 404

            resultados = []
            for key, m in miembros.items():
                # Obtener el nombre completo usando helper para soportar datos migrados
                nombre_completo_doc = get_full_name_from_doc(m)
                if nombre_a_buscar.lower() in nombre_completo_doc.lower():
                    año_ingreso_str = m.get('INGRESO', None)
                    # Determinar estatus (compatibilidad con claves antiguas)
                    estatus = m.get('ESTATUS', m.get('STATUS', 'Activo'))

                    if año_ingreso_str:
                        try:
                            int(año_ingreso_str)
                        except ValueError:
                            logger.error(f"Formato de año inválido para {nombre_completo_doc}: {año_ingreso_str}")
                    saldo_a_favor = m.get('saldo_a_favor', 0.00)

                    # Extraer nombres y apellidos si existen
                    nombres_doc = m.get('NOMBRES') or m.get('Nombres') or ''
                    apellidos_doc = m.get('APELLIDOS') or m.get('Apellidos') or ''
                    # Preparar la respuesta por miembro
                    resultados.append({
                        'Key': key,
                        'Email': m.get('EMAIL', 'N/A'),
                        'Ingreso': año_ingreso_str or 'N/A',
                        'Nombre Completo': nombre_completo_doc or 'N/A',
                        'Nombres': nombres_doc,
                        'Apellidos': apellidos_doc,
                        'EMPRESA': m.get('EMPRESA', ''),
                        'Teléfono': m.get('TELEFONO', 'N/A'),
                        'Estatus': estatus,
                        'Pagos': m.get('Pagos', {}),
                        'Deudas': m.get('Deudas', {}),
                        'saldo_a_favor': saldo_a_favor
                    })

            if resultados:
                return jsonify({'respuesta': resultados}), 200
            else:
                return jsonify({'message': f"No se encontraron miembros con el nombre '{nombre_a_buscar}'."}), 404

    except Exception as e:
        logger.error(f"Error durante la consulta: {e}", exc_info=True)
        return jsonify({'error': 'Hubo un problema al procesar la consulta.'}), 500

# Ruta para registrar pagos
@app.route('/registrar_pago', methods=['POST'])
def registrar_pago():
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        monto = float(data.get('monto', 0))
        forma_pago = data.get('forma_pago', '').strip()
        concepto_pago = data.get('concepto_pago', '').strip()
        descripcion_pago = data.get('descripcion_pago', '').strip()
        fecha_input = data.get('Fecha', '').strip()

        if fecha_input:
            fecha_registro = datetime.strptime(fecha_input, '%Y-%m-%d').strftime('%Y-%m-%d')
        else:
            panama_tz = pytz.timezone('America/Panama')
            fecha_registro = datetime.now(panama_tz).strftime('%Y-%m-%d')

        if not key_miembro or not forma_pago or not concepto_pago:
            return jsonify({'message': 'Faltan detalles para registrar el pago.'}), 400

        ref_miembro = db.reference(f'miembros/{key_miembro}')
        datos_miembro = ref_miembro.get()

        if not datos_miembro:
            return jsonify({'message': 'No se encontró el miembro.'}), 404

        categoria_miembro = datos_miembro.get('CATEGORIA', '').strip().upper()
        status_miembro = datos_miembro.get('STATUS', datos_miembro.get('ESTATUS', '')).strip().upper()
        es_vitalicio = (categoria_miembro == 'VITALICIO') or (status_miembro == 'VITALICIO')

        deudas = datos_miembro.get('Deudas', {})
        numero_recibo = generar_numero_recibo_global()
        
        monto_restante = monto
        pago_aplicado = 0
        
        if concepto_pago.upper() in ['CUOTA ANUAL PRONTO PAGO', 'CUOTA ANUAL PRONTO PAGO VITALICIO']:
            deuda_cuota_anual_key = next((k for k, d in deudas.items() if d.get('TipoDeuda', '').strip().upper() == 'CUOTA ANUAL'), None)
            if deuda_cuota_anual_key:
                total_annual_fee = 150.0 if es_vitalicio else 300.0
                effective_annual_fee = round(total_annual_fee * 0.90, 2)
                discount_amount = total_annual_fee - effective_annual_fee
                
                deuda_monto_actual = float(deudas[deuda_cuota_anual_key]['Monto'])
                paid_so_far = total_annual_fee - deuda_monto_actual
                required_final_payment = effective_annual_fee - paid_so_far

                ref_miembro.child(f'Deudas/{deuda_cuota_anual_key}').delete()
                pago_aplicado = deuda_monto_actual
                monto_restante = max(monto - required_final_payment, 0)

                registrar_en_historial(
                    ref_miembro, "Promoción", discount_amount,
                    "Descuento 10 % pronto pago cuota anual", fecha_registro, "N/A"
                )
                
                if not descripcion_pago:
                    descripcion_pago = "(Pronto pago 10 %)"
                else:
                    descripcion_pago += " (Pronto pago 10 %)"
        
        # Lógica para aplicar el pago a otras deudas
        deudas_actualizadas = ref_miembro.child('Deudas').get() or {}
        for key, deuda in sorted(deudas_actualizadas.items(), key=lambda item: item[1].get('Fecha', '')):
            if monto_restante <= 0:
                break
            deuda_monto = float(deuda.get('Monto', 0))
            if monto_restante >= deuda_monto:
                monto_restante -= deuda_monto
                ref_miembro.child(f'Deudas/{key}').delete()
            else:
                ref_miembro.child(f'Deudas/{key}/Monto').set(deuda_monto - monto_restante)
                monto_restante = 0

        nuevo_pago = {
            'Monto': monto,
            'FormaPago': forma_pago,
            'ConceptoPago': concepto_pago,
            'DescripcionPago': descripcion_pago,
            'NumeroRecibo': numero_recibo,
            'Fecha': fecha_registro,
            'Anulado': False,
            'ExcedenteAplicado': monto_restante
        }
        ref_miembro.child(f'Pagos/{numero_recibo}').set(nuevo_pago)

        detalle_para_historial = f"Concepto: {concepto_pago}"
        if descripcion_pago:
            detalle_para_historial += f" - Descripción: {descripcion_pago}"
        
        registrar_en_historial(ref_miembro, "Pago", monto, detalle_para_historial, fecha_registro, numero_recibo)
        
        # Lógica de envío de correo y PDF
        detalles_pago_pdf = {
            # Utilizar helper para obtener el nombre completo actualizado
            "NombreMiembro": get_full_name_from_doc(datos_miembro) or 'Estimado Miembro',
            "Empresa": datos_miembro.get('EMPRESA', ''),
            "NumeroRecibo": numero_recibo,
            "Fecha": fecha_registro,
            "Monto": monto,
            "ConceptoPago": concepto_pago,
            "DescripcionPago": descripcion_pago,
            "FormaPago": forma_pago
        }
        ruta_plantilla = 'templates/pdf/plantilla.pdf'
        ruta_salida_pdf = f'static/pdf/recibo_{numero_recibo}.pdf'
        rellenar_plantilla_pdf(ruta_plantilla, detalles_pago_pdf, deudas.values(), ruta_salida_pdf)

        email_destino = datos_miembro.get('EMAIL')
        if email_destino:
            asunto = f"Confirmación de Pago - Recibo #{numero_recibo}"
            cuerpo = f"""
Estimado {detalles_pago_pdf.get('NombreMiembro')},
Adjuntamos el recibo de su pago:
- Recibo: {numero_recibo}
- Monto: ${monto:.2f}
- Fecha: {fecha_registro}
- Concepto: {concepto_pago}.
"""
            enviar_correo_con_pdf(email_destino, asunto, cuerpo, ruta_salida_pdf)

        return jsonify({'message': f"Pago registrado correctamente. Recibo #{numero_recibo}."}), 201

    except Exception as e:
        logger.error(f"Error al registrar el pago: {e}", exc_info=True)
        return jsonify({'error': 'Error interno del servidor al registrar el pago.'}), 500
        
        
# Ruta para obtener información completa de un miembro
@app.route('/obtener_miembro', methods=['POST'])
def obtener_miembro():
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()

        if not key_miembro:
            logger.warning("Falta el key_miembro para obtener el miembro.")
            return jsonify({'message': 'Falta el key_miembro para obtener el miembro.'}), 400

        ref_miembro = db.reference(f'miembros/{key_miembro}')
        datos_miembro = ref_miembro.get()

        if not datos_miembro:
            logger.warning(f"No se encontró el miembro con la clave: {key_miembro}")
            return jsonify({'message': 'No se encontró el miembro con la clave proporcionada.'}), 404

        return jsonify({'respuesta': datos_miembro}), 200

    except Exception as e:
        logger.error(f"Error al obtener el miembro: {e}", exc_info=True)
        return jsonify({'error': 'Error al obtener el miembro.'}), 500

# Ruta para registrar deudas
@app.route('/registrar_deuda', methods=['POST'])
def registrar_deuda():
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        tipo_deuda = data.get('tipo_deuda', '').strip()
        monto = float(data.get('monto', 0))
        descripcion_deuda = data.get('descripcion_deuda', '').strip()
        fecha_input = data.get('fecha', '').strip()

        if not key_miembro or not tipo_deuda or not monto:
            return jsonify({'message': 'Faltan detalles para registrar la deuda.'}), 400

        ref_miembro = db.reference(f'miembros/{key_miembro}')
        if not ref_miembro.get():
            return jsonify({'message': 'No se encontró el miembro.'}), 404

        if fecha_input:
            fecha_actual = datetime.strptime(fecha_input, '%Y-%m-%d').strftime('%Y-%m-%d')
        else:
            fecha_actual = datetime.now(pytz.timezone('America/Panama')).strftime('%Y-%m-%d')
        
        nueva_deuda = {
            'TipoDeuda': tipo_deuda,
            'Monto': monto,
            'Descripcion': descripcion_deuda,
            'Fecha': fecha_actual
        }

        # --- INICIO DE LA LÓGICA CORREGIDA ---
        
        # 1. Obtenemos la referencia al nodo 'Deudas' y generamos un nuevo push ID SIN datos
        ref_deudas = ref_miembro.child('Deudas')
        nueva_deuda_ref = ref_deudas.push()
        
        # 2. CAPTURAMOS la clave única que Firebase acaba de generar
        id_unico_para_ambos = nueva_deuda_ref.key

        # 3. Ahora SÍ, guardamos los datos de la deuda usando esa clave
        nueva_deuda_ref.set(nueva_deuda)
        
        # 4. Llamamos a la función del historial, pero ahora le pasamos el ID que capturamos
        detalle_historial = f"Tipo de Deuda: {tipo_deuda}. Descripción: {descripcion_deuda}"
        
        # Obtenemos la referencia al historial para registrar la transacción
        ref_historial = ref_miembro.child('HistorialTransacciones')
        
        # Creamos el registro para el historial
        registro_historial = {
            'Tipo': 'Deuda',
            'Monto': monto,
            'Detalle': detalle_historial,
            'Fecha': fecha_actual
        }
        
        # Usamos la clave única para guardar en el historial, creando la conexión
        ref_historial.child(id_unico_para_ambos).set(registro_historial)

        logging.info(f"Deuda y registro de historial creados con ID compartido: {id_unico_para_ambos}")
        # --- FIN DE LA LÓGICA CORREGIDA ---

        return jsonify({'message': 'Deuda registrada y vinculada al historial correctamente.'}), 201

    except Exception as e:
        logger.error(f"Error al registrar la deuda: {e}", exc_info=True)
        return jsonify({'error': 'Error al registrar la deuda.'}), 500


# Ruta para cambiar el estatus de un miembro
@app.route('/cambiar_estatus', methods=['POST'])
def cambiar_estatus():
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        nuevo_estatus = data.get('nuevo_estatus', '').strip()

        # Validaciones de campos obligatorios
        if not key_miembro or not nuevo_estatus:
            logger.warning("Faltan datos para cambiar el estatus.")
            return jsonify({'message': 'Faltan datos para cambiar el estatus. Proporcione key_miembro y nuevo_estatus.'}), 400

        # Verificación de la existencia del miembro en la base de datos
        ref_miembro = db.reference(f'miembros/{key_miembro}')
        datos_miembro = ref_miembro.get()
        if not datos_miembro:
            logger.warning(f"No se encontró el miembro con la clave: {key_miembro}")
            return jsonify({'message': 'No se encontró el miembro con la clave proporcionada.'}), 404

        # Actualizar el estatus del miembro
        ref_miembro.update({'ESTATUS': nuevo_estatus})
        logger.info(f"Estatus del miembro {key_miembro} cambiado a {nuevo_estatus}.")

        return jsonify({'message': 'Estatus actualizado exitosamente.'}), 200

    except Exception as e:
        logger.error(f"Error al cambiar el estatus: {e}", exc_info=True)
        return jsonify({'error': 'Error al cambiar el estatus.'}), 500

# Ruta para asignar cuota anual a todos los miembros
@app.route('/asignar_cuota_anual', methods=['POST'])
def asignar_cuota_anual():
    try:
        ref_miembros = db.reference('miembros')
        miembros = ref_miembros.get()

        if not miembros:
            logger.warning("No se encontraron miembros para asignar la cuota anual.")
            return jsonify({'message': 'No se encontraron miembros para asignar la cuota anual.'}), 404

        current_year = datetime.now().year  # Obtener el año actual
        logger.info(f"Año actual: {current_year}")

        for key, miembro in miembros.items():
            # Obtener el campo 'ESTATUS'
            estatus_actual = miembro.get('ESTATUS', '').strip().lower()
            
            # Verificar si el estatus es 'inactivo' o 'licencia'
            if estatus_actual in ['inactivo', 'licencia']:
                logger.info(f"Miembro {key} tiene estatus '{estatus_actual}'. No se asignará cuota anual.")
                continue  # Saltar a la siguiente iteración

            # Obtener el año de ingreso
            ingreso = miembro.get('INGRESO')  # Asegúrate de que 'INGRESO' está en mayúsculas
            if ingreso is None:
                logger.warning(f"Miembro {key} no tiene el campo 'INGRESO'. Se omitirá.")
                continue

            # Validar que 'INGRESO' sea un entero
            try:
                year_of_enrollment = int(ingreso)
            except ValueError:
                logger.warning(f"Miembro {key} tiene un 'INGRESO' inválido: {ingreso}. Se omitirá.")
                continue

            # Verificar que el año de ingreso no sea en el futuro
            if year_of_enrollment > current_year:
                logger.warning(f"Miembro {key} tiene un 'INGRESO' en el futuro: {year_of_enrollment}. Se omitirá.")
                continue

            # Calcular los años de inscripción
            years_enrolled = current_year - year_of_enrollment
            logger.info(f"Miembro {key} ha estado inscrito durante {years_enrolled} años.")

            # Determinar el estatus y el monto de la cuota
            if years_enrolled >= 30:
                estatus_nuevo = 'Vitalicio'
                monto_cuota = 150.00
            else:
                estatus_nuevo = 'Activo'
                monto_cuota = 300.00

            logger.info(f"Miembro {key} es '{estatus_nuevo}'. Cuota asignada: {monto_cuota}.")

            # Evitar la asignación duplicada de la cuota anual para el año actual
            deudas = miembro.get('Deudas', {})
            cuota_asignada = False
            for deuda in deudas.values():
                if deuda.get('TipoDeuda') == 'CUOTA ANUAL':
                    fecha_deuda = deuda.get('Fecha')
                    if fecha_deuda:
                        try:
                            año_deuda = datetime.strptime(fecha_deuda, '%Y-%m-%d %H:%M:%S').year
                            if año_deuda == current_year:
                                cuota_asignada = True
                                logger.info(f"Miembro {key} ya tiene asignada la cuota anual para el año {current_year}.")
                                break
                        except ValueError:
                            logger.warning(f"Formato de fecha inválido para deuda de miembro {key}: {fecha_deuda}")

            if cuota_asignada:
                continue  # Saltar a la siguiente iteración

            # Actualizar el estatus en la base de datos
            ref_miembros.child(f"{key}/ESTATUS").set(estatus_nuevo)
            logger.info(f"Estatus actualizado a '{estatus_nuevo}' para el miembro {key}.")

            # Crear la nueva deuda
            ref_deudas = ref_miembros.child(f"{key}/Deudas")
            nueva_deuda = {
                'TipoDeuda': 'CUOTA ANUAL',
                'Monto': monto_cuota,
                'Descripcion': f'Cuota anual asignada como miembro {estatus_nuevo}',
                'Fecha': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }
            ref_deudas.push(nueva_deuda)
            logger.info(f"Cuota anual de {monto_cuota} asignada al miembro {key}.")
            
            ref_miembro = key
            monto = monto_cuota
            detalle_deuda = nueva_deuda['Descripcion']
            fecha_actual = nueva_deuda['Fecha']
            # Ahora sí, la llamada se mantiene igualita a como la tienes en el Blueprint
            registrar_en_historial(ref_miembro, "Deuda", monto, detalle_deuda, fecha_actual)
            logger.info("Registro en el historial completado.")
            

        return jsonify({'message': 'Cuota anual asignada a los miembros correspondientes.'}), 200

    except Exception as e:
        logger.error(f"Error al asignar la cuota anual: {e}", exc_info=True)
        return jsonify({'error': 'Error al asignar la cuota anual.'}), 500
    

    # Ruta para listar doctores
@app.route('/listar_doctores', methods=['GET'])
def listar_doctores():
    try:
        categoria_filtro = request.args.get('categoria', None)
        status_filtro = request.args.getlist('status')
        
        logger.info(f"Filtros recibidos: Categoria='{categoria_filtro}', Status={status_filtro}")
        status_filtro_normalizado = [s.strip().lower() for s in status_filtro]

        ref_miembros = db.reference('miembros')
        miembros = ref_miembros.get()

        if not miembros:
            return jsonify({"message": "No se encontraron doctores."}), 200

        doctores_filtrados = []
        for key, miembro in miembros.items():
            # Obtener el nombre completo consistente y sus componentes
            nombre_completo = get_full_name_from_doc(miembro) or 'N/A'
            nombres_m = miembro.get('NOMBRES') or miembro.get('Nombres') or ''
            apellidos_m = miembro.get('APELLIDOS') or miembro.get('Apellidos') or ''
            categoria_miembro = (miembro.get('CATEGORIA') or miembro.get('TIPO USUARIO') or '').strip()
            status_miembro = (miembro.get('STATUS') or miembro.get('ESTATUS') or '').strip()

            # Lógica de filtrado
            pasa_filtro_categoria = (not categoria_filtro) or (categoria_miembro.upper() == categoria_filtro.upper())
            pasa_filtro_status = (not status_filtro_normalizado) or (status_miembro.lower() in status_filtro_normalizado)

            if pasa_filtro_categoria and pasa_filtro_status:
                doctores_filtrados.append({
                    'Key'        : key,
                    'NOMBRE COMPLETO': nombre_completo,
                    'NOMBRES': nombres_m,
                    'APELLIDOS': apellidos_m,
                    'EMPRESA': miembro.get('EMPRESA', 'N/A'),
                    'EMAIL': miembro.get('EMAIL', 'N/A'),
                    'CATEGORIA': categoria_miembro if categoria_miembro else 'N/A',
                    'STATUS': status_miembro if status_miembro else 'N/A',
                    'FECHA ESTATUS': miembro.get('FECHA ESTATUS', 'N/A'),
                    'INGRESO': miembro.get('INGRESO', 'N/A'),
                })

        logger.info(f"Número de doctores filtrados: {len(doctores_filtrados)}")
        return jsonify({"respuesta": doctores_filtrados}), 200

    except Exception as e:
        logger.error(f"Error al listar doctores: {e}", exc_info=True)
        return jsonify({"error": "Ocurrió un error al listar doctores."}), 500
        
@app.route('/listar_todas_transacciones', methods=['GET'])
def listar_todas_transacciones():
    try:
        fecha_inicio = request.args.get('fecha_inicio', None)
        fecha_fin = request.args.get('fecha_fin', None)

        ref_miembros = db.reference('miembros')
        miembros = ref_miembros.get()

        if not miembros:
            return jsonify({'message': 'No se encontraron transacciones.'}), 404

        transacciones = []
        for key, miembro in miembros.items():
            pagos = miembro.get('Pagos', {})
            for numero_recibo, pago in pagos.items():
                fecha_str = pago.get('Fecha', '').strip()
                
                # Convertir la fecha correctamente
                try:
                    fecha_pago = datetime.strptime(fecha_str, '%Y-%m-%d %H:%M:%S')
                except ValueError:
                    try:
                        fecha_pago = datetime.strptime(fecha_str, '%Y-%m-%d')
                    except ValueError:
                        continue
                
                # Filtrar por fecha si se especifican
                if fecha_inicio:
                    fecha_inicio_dt = datetime.strptime(fecha_inicio, '%Y-%m-%d')
                    if fecha_pago < fecha_inicio_dt:
                        continue
                if fecha_fin:
                    fecha_fin_dt = datetime.strptime(fecha_fin, '%Y-%m-%d')
                    if fecha_pago > fecha_fin_dt:
                        continue

                # Verificar si la transacción es una anulación
                es_anulado = pago.get('Cancelado', False)
                monto = float(pago.get('Monto', 0.00))

                if es_anulado:
                    concepto = "Anulación"
                    monto = -abs(monto)  # Poner el monto en negativo para diferenciación
                    descripcion = pago.get('MotivoCancelacion', 'Sin motivo')
                else:
                    concepto = pago.get('ConceptoPago', 'N/A')
                    descripcion = ""

                transacciones.append({
                    'Key'        : key,
                    'NumeroRecibo': numero_recibo,
                    'Monto': monto,
                    'Concepto': concepto,
                    'Descripcion': descripcion,
                    'Fecha': fecha_str,
                    'FormaPago': pago.get('FormaPago', 'N/A'),
                    # Utilizar helper para obtener nombre completo actualizado
                    'Miembro': get_full_name_from_doc(miembro) or 'N/A',
                    # Incluir nombres y apellidos por separado para el frontend
                    'Nombres': miembro.get('NOMBRES') or miembro.get('Nombres') or '',
                    'Apellidos': miembro.get('APELLIDOS') or miembro.get('Apellidos') or '',
                    'Anulado': es_anulado
                })

        if not transacciones:
            return jsonify({'message': 'No se encontraron transacciones en el rango especificado.'}), 200

        return jsonify({'respuesta': transacciones}), 200

    except Exception as e:
        logger.error(f"Error al listar todas las transacciones: {e}", exc_info=True)
        return jsonify({'error': 'Error al listar todas las transacciones.'}), 500

@app.route('/cancelar_recibo', methods=['POST'])
def cancelar_recibo():
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        numero_recibo = str(data.get('numero_recibo', '')).strip()
        motivo_cancelacion = data.get('motivo_cancelacion', '').strip()

        if not key_miembro or not numero_recibo or not motivo_cancelacion:
            return jsonify({
                'message': 'Faltan datos para cancelar el recibo (key_miembro, numero_recibo, motivo_cancelacion).'
            }), 400

        ref_pago = db.reference(f'miembros/{key_miembro}/Pagos/{numero_recibo}')
        pago = ref_pago.get()

        if not pago:
            return jsonify({'message': 'No se encontró el recibo.'}), 404

        # Verificar si ya está cancelado
        if pago.get('Cancelado', False):
            return jsonify({'message': 'El recibo ya está cancelado.'}), 400

        # Marcar el recibo como cancelado en Firebase
        ref_pago.update({
            'Cancelado': True,
            'FechaCancelacion': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'MotivoCancelacion': motivo_cancelacion
        })

        # Obtener la info necesaria para el historial
        monto_original = float(pago.get('Monto', 0.0))
        forma_pago = pago.get('FormaPago', 'N/A')
        concepto_pago = pago.get('ConceptoPago', 'N/A')

        # Referencia al miembro
        ref_miembro = db.reference(f'miembros/{key_miembro}')

        # Armar el detalle de la anulación
        detalle_anulacion = (
            f"Forma de Pago: {forma_pago}. "
            f"Concepto: {concepto_pago}. "
            f"Recibo anulado #{numero_recibo}. "
            f"Motivo: {motivo_cancelacion}"
        )

        fecha_anulacion = datetime.now().strftime('%Y-%m-%d')  # o %Y-%m-%d %H:%M:%S, como prefieras

        # Registrar anulación en el historial (con monto negativo):
        registrar_en_historial(
            ref_miembro,
            "Anulación",
            -abs(monto_original), 
            detalle_anulacion,
            fecha_anulacion,
            numero_recibo
        )

        # Si quieres revertir lógicamente el saldo_a_favor o reactivar la deuda
        # que había pagado este recibo, aquí tendrías que reponerlo/manualmente
        # en la BD, pues de lo contrario el pago sigue "restando" en la contabilidad.

        # Enviar email de anulación si gustas
        email_destino = db.reference(f'miembros/{key_miembro}/EMAIL').get()
        if email_destino:
            asunto = f"Recibo #{numero_recibo} Anulado"
            cuerpo = (
                f"Estimado {pago.get('Empresa') or pago.get('NombreMiembro', 'Miembro')},\n\n"
                f"El recibo #{numero_recibo} ha sido anulado.\n"
                f"Motivo: {motivo_cancelacion}\n\n"
                "Saludos,\nSPO Administración."
            )
            # Llamada a tu función que envía correos simples o con PDF (según tu implementación)
            msg = MIMEMultipart()
            msg['From'] = "sporecibos@argotes.com"
            msg['To'] = email_destino
            msg['Subject'] = asunto
            msg.attach(MIMEText(cuerpo, 'plain'))

            with smtplib.SMTP_SSL("smtp.titan.email", 465) as server:
                server.login("sporecibos@argotes.com", "123R@mbo456")
                server.sendmail(msg['From'], msg['To'], msg.as_string())

        return jsonify({
            'message': f"Recibo {numero_recibo} cancelado y registrado en historial con monto negativo."
        }), 200

    except Exception as e:
        logger.error(f"Error al cancelar el recibo: {e}", exc_info=True)
        return jsonify({'error': 'Error al cancelar el recibo.'}), 500
        
@app.route('/anular_recibo', methods=['POST'])
def anular_recibo():
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        numero_recibo = str(data.get('numero_recibo', '')).strip()
        motivo_cancelacion = data.get('motivo_cancelacion', '').strip()

        if not key_miembro or not numero_recibo or not motivo_cancelacion:
            return jsonify({'message': 'Faltan datos para cancelar el recibo...'}), 400

        # 1. Actualizar en DB: marcar el recibo como cancelado
        ref_pago = db.reference(f'miembros/{key_miembro}/Pagos/{numero_recibo}')
        pago = ref_pago.get()

        if not pago:
            return jsonify({'message': 'No se encontró el recibo.'}), 404

        if pago.get('Cancelado', False):
            return jsonify({'message': 'El recibo ya está cancelado.'}), 400

        ref_pago.update({
            'Cancelado': True,
            'FechaCancelacion': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'MotivoCancelacion': motivo_cancelacion
        })

        # 2. Registrar en el historial la anulación
        # Extraemos los datos necesarios del pago
        monto_original = float(pago.get('Monto', 0.0))
        forma_pago = pago.get('FormaPago', 'N/A')
        concepto_pago = pago.get('ConceptoPago', 'N/A')
        fecha_anulacion = datetime.now().strftime('%Y-%m-%d')  # o con hora si lo prefieres

        detalle_anulacion = (
            f"Forma de Pago: {forma_pago}. "
            f"Concepto: {concepto_pago}. "
            f"Recibo anulado #{numero_recibo}. "
            f"Motivo: {motivo_cancelacion}"
        )

        # Obtenemos la referencia del miembro
        ref_miembro = db.reference(f'miembros/{key_miembro}')
        registrar_en_historial(ref_miembro, "Anulación", -abs(monto_original), detalle_anulacion, fecha_anulacion, numero_recibo)

        # 3. Enviar correo de notificación
        ref_miembro_datos = ref_miembro.get()
        email_destino = ref_miembro_datos.get('EMAIL', None)

        if email_destino:
            asunto = f"Recibo #{numero_recibo} Anulado"
            cuerpo = f"""
Estimado {ref_miembro_datos.get('NOMBRE COMPLETO', 'Doctor')},

El recibo #{numero_recibo} ha sido anulado.
Motivo: {motivo_cancelacion}.

Saludos,
SPO, Administración.
"""
            msg = MIMEMultipart()
            msg['From'] = "sporecibos@argotes.com"
            msg['To'] = email_destino
            msg['Subject'] = asunto
            msg.attach(MIMEText(cuerpo, 'plain'))

            with smtplib.SMTP_SSL("smtp.titan.email", 465) as server:
                server.login("sporecibos@argotes.com", "123R@mbo456")
                server.sendmail(msg['From'], msg['To'], msg.as_string())

        # 4. Responder al front-end
        return jsonify({'message': f"Recibo {numero_recibo} cancelado y registrado en el historial, correo enviado."}), 200

    except Exception as e:
        logger.error(f"Error al cancelar el recibo: {e}", exc_info=True)
        return jsonify({'error': 'Error al cancelar el recibo.'}), 500

@app.route('/registrar_credito', methods=['POST'])
def registrar_credito():
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        monto = float(data.get('monto', 0))
        descripcion_credito = data.get('descripcion_credito', '').strip()
        fecha_credito = data.get('fecha_credito', '').strip()

        # Validación de campos obligatorios
        if not key_miembro or monto <= 0:
            logger.warning("Datos incompletos para registrar el crédito.")
            return jsonify({'message': 'Faltan detalles para registrar el crédito. Proporcione key_miembro y un monto mayor a 0.'}), 400

        # Si no se proporciona la fecha, se usa la fecha actual (solo fecha)
        if not fecha_credito:
            fecha_credito = datetime.now().strftime('%Y-%m-%d')
        else:
            try:
                # Se espera el formato "YYYY-MM-DD"
                parsed_fecha = datetime.strptime(fecha_credito, '%Y-%m-%d')
                fecha_credito = parsed_fecha.strftime('%Y-%m-%d')
            except ValueError:
                # Si el formato no es el esperado, se asigna la fecha actual
                fecha_credito = datetime.now().strftime('%Y-%m-%d')

        # Verificar la existencia del miembro en la base de datos
        ref_miembro = db.reference(f'miembros/{key_miembro}')
        datos_miembro = ref_miembro.get()
        if not datos_miembro:
            logger.warning(f"No se encontró el miembro con la clave: {key_miembro}")
            return jsonify({'message': 'No se encontró el miembro con la clave proporcionada.'}), 404

        # Crear el registro de crédito
        nuevo_credito = {
            'Monto': monto,
            'Descripcion': descripcion_credito,  # Mantenemos "Descripcion" para consistencia
            'Fecha': fecha_credito
        }

        # Guardar el crédito en la rama "Creditos" del miembro
        ref_creditos = ref_miembro.child('Creditos')
        ref_creditos.push(nuevo_credito)
        logger.info(f"Crédito registrado para el miembro {key_miembro}: Monto: {monto}")
        
        detalle_credito = f"Crédito registrado. Descripción: {descripcion_credito}"
        registrar_en_historial(ref_miembro, "Crédito", monto, detalle_credito, fecha_credito)
        logger.info("Registro en el historial de crédito completado.")
         
        return jsonify({'message': 'Crédito registrado exitosamente.'}), 201

    except Exception as e:
        logger.error(f"Error al registrar el crédito: {e}", exc_info=True)
        return jsonify({'error': 'Error al registrar el crédito.'}), 500
        
        
        
@app.route('/enviar_estado_cuenta', methods=['POST'])
def enviar_estado_cuenta():
    print("DEBUG /enviar_estado_cuenta: Se ha invocado la ruta.", flush=True)
    try:
        print("DEBUG /enviar_estado_cuenta: Entrando en el bloque try.", flush=True)
        data = request.get_json()
        
        pdf_base64 = data.get('pdf')    # Recibe el PDF en base64
        email_destino = data.get('email')  # Recibe el email

        print("DEBUG /enviar_estado_cuenta: Después de leer data. "
              f"pdf_base64 length: {len(pdf_base64) if pdf_base64 else 0}, "
              f"email_destino: {email_destino}", flush=True)

        if not pdf_base64 or not email_destino:
            print("DEBUG /enviar_estado_cuenta: Faltan datos, devolviendo 400", flush=True)
            return jsonify({'error': 'Faltan datos (email o PDF).'}), 400

        print("DEBUG /enviar_estado_cuenta: Decodificando base64", flush=True)
        pdf_bytes = base64.b64decode(pdf_base64)
        pdf_path = f"static/pdf/estado_cuenta_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf"

        import os
        os.makedirs("static/pdf", exist_ok=True)

        print("DEBUG /enviar_estado_cuenta: Guardando PDF en disco", flush=True)
        with open(pdf_path, "wb") as f:
            f.write(pdf_bytes)

        asunto = "Estado de Cuenta - SPO Administración"
        cuerpo = (
            "Estimado usuario,\n\n"
            "Adjuntamos su estado de cuenta.\n\n"
            "Saludos,\n"
            "SPO Administración."
        )

        print("DEBUG /enviar_estado_cuenta: Llamando a enviar_correo_con_pdf", flush=True)
        enviar_correo_con_pdf(email_destino, asunto, cuerpo, pdf_path)

        print("DEBUG /enviar_estado_cuenta: Después de enviar_correo_con_pdf", flush=True)
        return jsonify({'message': 'Estado de cuenta enviado correctamente.'}), 200

    except Exception as e:
        print(f"Error al enviar estado de cuenta: {e}", flush=True)
        return jsonify({'error': 'Error al enviar el estado de cuenta.'}), 500
        
        
@app.route('/reenviar_recibo', methods=['POST'])
def reenviar_recibo():
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        numero_recibo = data.get('numero_recibo', '').strip()
        email_destino = data.get('email', '').strip()

        if not key_miembro or not numero_recibo or not email_destino:
            return jsonify({'error': 'Faltan datos (key_miembro, numero_recibo o email).'}), 400

        # Ruta del PDF (por ejemplo, "static/pdf/recibo_1234.pdf")
        import os
        pdf_path = f"static/pdf/recibo_{numero_recibo}.pdf"

        # Verificar que el PDF exista
        if not os.path.exists(pdf_path):
            return jsonify({'error': f"No se encontró el PDF del recibo #{numero_recibo}."}), 404

        # Enviar por correo
        asunto = f"Reenvío Recibo #{numero_recibo} - SPO Administración"
        cuerpo = (
            "Estimado usuario,\n\n"
            f"Adjuntamos nuevamente el recibo #{numero_recibo} solicitado.\n\n"
            "Saludos,\n"
            "SPO Administración."
        )
        enviar_correo_con_pdf(email_destino, asunto, cuerpo, pdf_path)

        return jsonify({
            'message': f"Recibo #{numero_recibo} reenviado exitosamente a {email_destino}."
        }), 200

    except Exception as e:
        print(f"Error al reenviar recibo: {e}", flush=True)
        return jsonify({'error': 'Error al reenviar el recibo.'}), 500 
        
        
@app.route('/listar_anulados', methods=['GET'])
def listar_anulados():
    try:
        ref_miembros = db.reference('miembros')
        miembros = ref_miembros.get()

        if not miembros:
            return jsonify({'message': 'No se encontraron transacciones anuladas.'}), 200

        anulados = []
        for key, miembro in miembros.items():
            pagos = miembro.get('Pagos', {})
            if not pagos:
                continue  # Si no hay pagos, saltar este miembro

            for numero_recibo, pago in pagos.items():
                if pago.get('Cancelado', False):  # Filtrar los que están marcados como anulados
                    anulados.append({
                        'NumeroRecibo': numero_recibo,
                        'Miembro': miembro.get('NOMBRE COMPLETO', 'N/A'),
                        'Monto': pago.get('Monto', 0.00),
                        'Motivo': pago.get('MotivoCancelacion', 'Sin motivo'),
                        'FechaCancelacion': pago.get('FechaCancelacion', 'N/A')
                    })

        if not anulados:
            return jsonify({'message': 'No hay recibos anulados'}), 200

        return jsonify({'respuesta': anulados}), 200

    except Exception as e:
        logger.error(f"Error al listar las transacciones anuladas: {e}", exc_info=True)
        return jsonify({'error': 'Error al listar las transacciones anuladas.'}), 500
        

@app.route('/eliminar_usuario', methods=['POST'])
def eliminar_usuario():
    try:
        data = request.get_json()
        user_id = data.get('user_id', '').strip()
        
        if not user_id:
            return jsonify({'error': 'Falta user_id para eliminar el usuario'}), 400
        
        ref_usuario = db.reference(f'miembros/{user_id}')
        usuario_actual = ref_usuario.get()
        
        if not usuario_actual:
            return jsonify({'error': 'Usuario no encontrado'}), 404
        
        # Se elimina el nodo entero del usuario
        ref_usuario.delete()
        
        return jsonify({'message': f'Usuario {user_id} eliminado correctamente.'}), 200
    
    except Exception as e:
        logger.error(f"Error al eliminar usuario: {e}", exc_info=True)
        return jsonify({'error': 'Error al eliminar usuario.'}), 500


# -----------------------------------------------------------------------------
# Ruta one-shot para migrar nombres
#
# Esta ruta recorre todos los miembros almacenados y, para aquellos que
# todavía no poseen los campos 'NOMBRES' y 'APELLIDOS', los genera a
# partir del campo heredado 'NOMBRE COMPLETO'.  También actualiza el
# campo 'NOMBRE COMPLETO' usando la construcción derivada, lo que
# garantiza que no queden inconsistencias después de la migración.  Se
# recomienda ejecutar esta ruta una sola vez después de desplegar la
# actualización que introduce los campos separados de nombres.
@app.route('/migrar_nombres', methods=['POST'])
def migrar_nombres():
    try:
        ref_miembros = db.reference('miembros')
        miembros = ref_miembros.get()
        if not miembros:
            return jsonify({'message': 'No hay miembros para migrar.'}), 200

        total_actualizados = 0
        for key, miembro in miembros.items():
            nombres_existentes = miembro.get('NOMBRES') or miembro.get('Nombres')
            apellidos_existentes = miembro.get('APELLIDOS') or miembro.get('Apellidos')
            if nombres_existentes and apellidos_existentes:
                # Ya migrado
                continue
            nombre_completo_existente = miembro.get('NOMBRE COMPLETO') or miembro.get('Nombre Completo') or ''
            if not nombre_completo_existente:
                continue
            nombres_split, apellidos_split = split_nombre_completo(nombre_completo_existente)
            nuevo_nombre_completo = construir_nombre_completo(nombres_split, apellidos_split)
            updates = {
                'NOMBRES': nombres_split,
                'APELLIDOS': apellidos_split,
                'NOMBRE COMPLETO': nuevo_nombre_completo
            }
            ref_miembros.child(key).update(updates)
            total_actualizados += 1
        return jsonify({'message': f'Migración completada. Miembros actualizados: {total_actualizados}'}), 200
    except Exception as e:
        logger.error(f"Error en migración de nombres: {e}", exc_info=True)
        return jsonify({'error': 'Error durante la migración de nombres.'}), 500
        
        
        
        

        
        
        
        
        
        
        
        
        
        
        
        
     
    

# Corre el servidor
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8096)
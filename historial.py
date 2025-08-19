# historial.py
from flask import Blueprint, request, jsonify
from firebase_admin import db
from datetime import datetime
import logging
from flask_cors import cross_origin

# Crear el Blueprint para el historial
historial_bp = Blueprint('historial_bp', __name__)

def registrar_en_historial(ref_miembro, tipo, monto, detalle, fecha, numero_recibo=None):
    """
    Registra un nuevo registro en el historial de transacciones del miembro.
    
    Parámetros:
      - ref_miembro: Referencia del miembro en Firebase.
      - tipo: Tipo de transacción ("Pago", "Deuda", "Crédito", etc.).
      - monto: Monto de la transacción.
      - detalle: Cadena con la información adicional.
      - fecha: Fecha de la transacción en formato "YYYY-MM-DD".
      - numero_recibo: (Opcional) El número de recibo asociado.
    """
    try:
        historial_ref = ref_miembro.child('HistorialTransacciones')
        nuevo_registro = {
            'Tipo': tipo,
            'Monto': monto,
            'Detalle': detalle,
            'Fecha': fecha
        }
        if numero_recibo:
            nuevo_registro['NumeroRecibo'] = numero_recibo
        
        historial_ref.push(nuevo_registro)
        logging.info(f"Historial registrado para miembro: Tipo={tipo}, Monto={monto}")
    except Exception as e:
        logging.error(f"Error en la función registrar_en_historial: {e}", exc_info=True)


@historial_bp.route('/registrar_historial_pago', methods=['POST'])
def registrar_historial_pago():
    """
    Registra en el historial un pago realizado por el miembro.
    
    Se espera recibir un JSON con:
      - key_miembro: Clave del miembro.
      - monto: Monto del pago.
      - forma_pago: Forma en la que se realizó el pago.
      - concepto_pago: Concepto del pago.
      - descripcion_pago: Descripción adicional del pago.
      - (Opcional) numero_recibo: Número de recibo.
      - (Opcional) fecha_registro: Fecha en formato "YYYY-MM-DD". Si no se envía, se usa la fecha actual.
    """
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        monto = float(data.get('monto', 0))
        forma_pago = data.get('forma_pago', '').strip()
        concepto_pago = data.get('concepto_pago', '').strip()
        descripcion_pago = data.get('descripcion_pago', '').strip()
        numero_recibo = data.get('numero_recibo', '').strip()
        
        fecha_registro = data.get('fecha_registro', '').strip()
        if not fecha_registro:
            fecha_registro = datetime.now().strftime('%Y-%m-%d')
        
        if not key_miembro or monto <= 0:
             return jsonify({'error': 'Faltan datos obligatorios (key_miembro, monto).'}), 400

        ref_miembro = db.reference(f'miembros/{key_miembro}')
        
        # --- ESTA ES LA PARTE CORREGIDA ---
        detalle_pago = f"Forma de Pago: {forma_pago}. Concepto: {concepto_pago}. Descripción: {descripcion_pago}"
        registrar_en_historial(ref_miembro, "Pago", monto, detalle_pago, fecha_registro, numero_recibo)
        # --- FIN DE LA CORRECCIÓN ---
        
        return jsonify({'message': 'Historial de pago registrado.'}), 201
    except Exception as e:
        logging.error(f"Error al registrar historial de pago: {e}", exc_info=True)
        return jsonify({'error': 'Error al registrar el historial de pago.'}), 500

@historial_bp.route('/registrar_historial_deuda', methods=['POST'])
def registrar_historial_deuda():
    """
    Registra en el historial una deuda asignada al miembro.
    
    Se espera recibir un JSON con:
      - key_miembro: Clave del miembro.
      - tipo_deuda: Tipo de deuda (por ejemplo, "CUOTA ANUAL", "OTROS", etc.).
      - monto: Monto de la deuda.
      - descripcion_deuda: Descripción adicional de la deuda.
      - (Opcional) fecha_deuda: Fecha en formato "YYYY-MM-DD". Si no se envía, se usa la fecha actual.
    """
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        tipo_deuda = data.get('tipo_deuda', '').strip()
        monto = float(data.get('monto', 0))
        descripcion_deuda = data.get('descripcion_deuda', '').strip()
        
        fecha_deuda = data.get('fecha_deuda', '').strip()
        if not fecha_deuda:
            fecha_deuda = datetime.now().strftime('%Y-%m-%d')
        
        ref_miembro = db.reference(f'miembros/{key_miembro}')
        
        detalle_deuda = f"Tipo de Deuda: {tipo_deuda}. Descripción: {descripcion_deuda}"
        registrar_en_historial(ref_miembro, "Deuda", monto, detalle_deuda, fecha_deuda)
        
        return jsonify({'message': 'Historial de deuda registrado.'}), 201
    except Exception as e:
        logging.error(f"Error al registrar historial de deuda: {e}", exc_info=True)
        return jsonify({'error': 'Error al registrar el historial de deuda.'}), 500

@historial_bp.route('/registrar_historial_credito', methods=['POST'])
def registrar_historial_credito():
    """
    Registra en el historial un crédito otorgado al miembro.
    
    Se espera recibir un JSON con:
      - key_miembro: Clave del miembro.
      - monto: Monto del crédito.
      - descripcion_credito: Descripción adicional del crédito.
      - (Opcional) fecha_credito: Fecha en formato "YYYY-MM-DD". Si no se envía, se usa la fecha actual.
    """
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro', '').strip()
        monto = float(data.get('monto', 0))
        descripcion_credito = data.get('descripcion_credito', '').strip()
        
        fecha_credito = data.get('fecha_credito', '').strip()
        if not fecha_credito:
            fecha_credito = datetime.now().strftime('%Y-%m-%d')
        
        ref_miembro = db.reference(f'miembros/{key_miembro}')
        
        detalle_credito = f"Crédito registrado. Descripción: {descripcion_credito}"
        registrar_en_historial(ref_miembro, "Crédito", monto, detalle_credito, fecha_credito)
        
        return jsonify({'message': 'Historial de crédito registrado.'}), 201
    except Exception as e:
        logging.error(f"Error al registrar historial de crédito: {e}", exc_info=True)
        return jsonify({'error': 'Error al registrar el historial de crédito.'}), 500
        
@historial_bp.route('/registrar_historial_anulacion', methods=['POST'])
def registrar_historial_anulacion():
    """
    Registra en el historial la anulación de un pago.
    
    Se espera recibir un JSON con:
      - key_miembro: Clave del miembro.
      - monto: Monto del pago anulado.
      - forma_pago: Forma en la que se realizó el pago original.
      - concepto_pago: Concepto del pago anulado.
      - motivo_cancelacion: Motivo por el cual se anula el pago.
      - numero_recibo: Número de recibo del pago anulado.
      - (Opcional) fecha_anulacion: Fecha de la anulación en formato "YYYY-MM-DD". Si no se envía, se usa la fecha actual.
    """
    try:
        data = request.get_json()

        key_miembro = data.get('key_miembro', '').strip()
        monto = float(data.get('monto', 0))  # Monto ya debería venir negativo desde el backend
        forma_pago = data.get('forma_pago', '').strip()
        concepto_pago = data.get('concepto_pago', '').strip()
        motivo_cancelacion = data.get('motivo_cancelacion', '').strip()
        numero_recibo = data.get('numero_recibo', '').strip()

        if not key_miembro or monto == 0 or not forma_pago or not concepto_pago or not motivo_cancelacion or not numero_recibo:
            return jsonify({'error': 'Faltan datos obligatorios para registrar la anulación.'}), 400

        fecha_anulacion = data.get('fecha_anulacion', '').strip()
        if not fecha_anulacion:
            fecha_anulacion = datetime.now().strftime('%Y-%m-%d')

        ref_miembro = db.reference(f'miembros/{key_miembro}')
        
        detalle_anulacion = f"Forma de Pago: {forma_pago}. Concepto: {concepto_pago}. Descripción: Anulación del recibo #{numero_recibo}. Motivo: {motivo_cancelacion}"

        registrar_en_historial(ref_miembro, "Anulación", monto, detalle_anulacion, fecha_anulacion, numero_recibo)

        return jsonify({'message': 'Historial de anulación registrado correctamente.'}), 201
    
    except Exception as e:
        logging.error(f"Error al registrar historial de anulación: {e}", exc_info=True)
        return jsonify({'error': 'Error al registrar el historial de anulación.'}), 500      

@historial_bp.route('/listar_historial', methods=['GET'])
def listar_historial():
    """
    Lista el historial de transacciones de un miembro específico.
    
    Se espera recibir los siguientes parámetros en la URL:
      - key_miembro: Clave del miembro.
      - (Opcional) fecha_inicio: Fecha de inicio en formato "YYYY-MM-DD".
      - (Opcional) fecha_fin: Fecha de fin en formato "YYYY-MM-DD".
      
    Retorna un JSON con las transacciones encontradas.
    """
    try:
        key_miembro = request.args.get('key_miembro', '').strip()
        if not key_miembro:
            return jsonify({'error': 'Falta el parámetro key_miembro.'}), 400

        ref_historial = db.reference(f'miembros/{key_miembro}/HistorialTransacciones')
        historial_data = ref_historial.get()

        if not historial_data:
            return jsonify({'respuesta': []})

        transacciones = []
        for key, transaccion in historial_data.items():
            transaccion['historial_id'] = key
            transacciones.append(transaccion)

        fecha_inicio_str = request.args.get('fecha_inicio', '').strip()
        fecha_fin_str = request.args.get('fecha_fin', '').strip()

        if fecha_inicio_str:
            dt_inicio = datetime.strptime(fecha_inicio_str, '%Y-%m-%d').date()
            transacciones = [
                t for t in transacciones
                if datetime.strptime(t.get('Fecha', '1900-01-01'), '%Y-%m-%d').date() >= dt_inicio
            ]
        if fecha_fin_str:
            dt_fin = datetime.strptime(fecha_fin_str, '%Y-%m-%d').date()
            transacciones = [
                t for t in transacciones
                if datetime.strptime(t.get('Fecha', '2100-12-31'), '%Y-%m-%d').date() <= dt_fin
            ]

        transacciones = sorted(transacciones, key=lambda t: t.get('Fecha', ''), reverse=True)

        return jsonify({'respuesta': transacciones}), 200
        
    except Exception as e:
        if isinstance(e, ValueError) and 'does not match format' in str(e):
            logging.error(f"Error de formato de fecha en el historial: {e}")
            return jsonify({'error': 'Una o más transacciones tienen un formato de fecha inválido.'}), 500
            
        logging.error(f"Error al listar historial: {e}", exc_info=True)
        return jsonify({'error': 'Error al obtener el historial de transacciones.'}), 500  
        
@historial_bp.route('/eliminar_transaccion', methods=['POST'])
def eliminar_transaccion():
    """
    Elimina una transacción específica del historial de un miembro.
    """
    try:
        data = request.get_json()
        key_miembro = data.get('key_miembro')
        historial_id = data.get('historial_id')

        if not key_miembro or not historial_id:
            return jsonify({'error': 'Faltan datos (key_miembro o historial_id).'}), 400

        ref_transaccion = db.reference(f'miembros/{key_miembro}/HistorialTransacciones/{historial_id}')

        if ref_transaccion.get() is None:
            return jsonify({'error': 'La transacción no existe o ya fue eliminada.'}), 404

        ref_transaccion.delete()
        
        # Opcional pero MUY recomendado: Eliminar también la deuda del nodo 'Deudas'
        # si el ID del historial es el mismo que la clave de la deuda.
        ref_deuda_original = db.reference(f'miembros/{key_miembro}/Deudas/{historial_id}')
        if ref_deuda_original.get():
            ref_deuda_original.delete()
            logging.info(f"Referencia de deuda {historial_id} también eliminada del nodo Deudas.")

        logging.info(f"Transacción {historial_id} del miembro {key_miembro} eliminada correctamente.")
        return jsonify({'message': 'Deuda eliminada correctamente del historial.'}), 200

    except Exception as e:
        logging.error(f"Error al eliminar la transacción: {e}", exc_info=True)
        return jsonify({'error': 'Error interno al eliminar la transacción.'}), 500

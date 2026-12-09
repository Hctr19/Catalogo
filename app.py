import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timedelta
from io import BytesIO
from sqlalchemy import create_engine, text

# --- LIBRERÍAS DE DISEÑO ---
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from PIL import Image

# --- CONFIGURACIÓN DE PÁGINA ---
st.set_page_config(page_title="ARIZONE - Multi App 2026", layout="wide")

# Ruta de la fuente
FONT_BOLD_PATH = "Arial Bold.ttf"

# --- LÓGICA DE AUTORELLENO DE ESTADOS (MÉXICO) ---
def obtener_estado_por_cp(cp):
    if not cp or len(cp) < 2: return ""
    prefijo = cp[:2]
    mapeo = {
        "01": "CX", "02": "CX", "03": "CX", "04": "CX", "05": "CX", "06": "CX", "07": "CX", "08": "CX", "09": "CX", "10": "CX", "11": "CX", "12": "CX", "13": "CX", "14": "CX", "15": "CX", "16": "CX",
        "20": "AG", "21": "BC", "22": "BC", "23": "BS", "24": "CM", "29": "CH", "30": "CH", "31": "CH", "32": "CH", "33": "CH", "34": "DG", "35": "DG", "36": "GT", "37": "GT", "38": "GT", "39": "GR",
        "40": "GR", "41": "GR", "42": "HG", "43": "HG", "44": "JC", "45": "JC", "46": "JC", "47": "JC", "48": "JC", "49": "JC", "50": "EM", "51": "EM", "52": "EM", "53": "EM", "54": "EM", "55": "EM", "56": "EM", "57": "EM",
        "58": "MI", "59": "MI", "60": "MI", "61": "MI", "62": "MO", "63": "NA", "64": "NL", "65": "NL", "66": "NL", "67": "NL", "68": "OA", "69": "OA", "70": "OA", "71": "OA", "72": "PU", "73": "PU", "74": "PU", "75": "PU",
        "76": "QT", "77": "QR", "78": "SL", "79": "SL", "80": "SI", "81": "SI", "82": "SI", "83": "SO", "84": "SO", "85": "SO", "86": "TB", "87": "TM", "88": "TM", "89": "TM", "90": "TL", "91": "VE", "92": "VE", "93": "VE", "94": "VE", "95": "VE", "96": "VE", "97": "YU", "98": "ZA", "99": "ZA"
    }
    return mapeo.get(prefijo, "")

# ==========================================
# MÓDULO: COTIZADOR (OPTIMIZADO)
# ==========================================

@st.cache_data(show_spinner="Cargando empaques de Envia...")
def obtener_paquetes_envia(token):
    try:
        url = "https://queries.envia.com/company-packages"
        headers = {"Authorization": f"Bearer {token}"}
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
            if isinstance(data, dict) and "data" in data:
                d = data["data"]
                if isinstance(d, dict):
                    user_pkg = d.get("userPackages", [])
                    comp_pkg = d.get("companyPackages", [])
                    # Garantizar que sean listas
                    if not isinstance(user_pkg, list):
                        user_pkg = []
                    if not isinstance(comp_pkg, list):
                        comp_pkg = []
                    return user_pkg + comp_pkg
                elif isinstance(d, list):
                    return d
            elif isinstance(data, list):
                return data
    except Exception as e:
        pass
    return []


def _filtrar_paquetes(paquetes, filtro):
    """Filtra paquetes de Envia por texto en descripcion/contenido/nombre."""
    if not paquetes:
        return []
    filtro = (filtro or "").strip().lower()
    return [p for p in paquetes
            if not filtro or filtro in (p.get("description") or p.get("content") or p.get("name") or "").lower()]


def _opciones_paquetes(paquetes_filtrados, primera_opcion):
    """Arma la lista de opciones con etiqueta y el dict etiqueta -> paquete."""
    opciones = [primera_opcion]
    paquetes_dict = {}
    for p in paquetes_filtrados:
        nombre = p.get("description") or p.get("content") or p.get("name") or f"Paquete #{p.get('package_id', '')}"
        desc = f"📦 {nombre} ({p.get('length', 0)}x{p.get('width', 0)}x{p.get('height', 0)} cm - {p.get('weight', 0)} kg)"
        opciones.append(desc)
        paquetes_dict[desc] = p
    return opciones, paquetes_dict

@st.cache_data(show_spinner=False)
def obtener_detalles_por_cp(cp):
    if not cp or len(cp) < 5:
        return "", ""
    try:
        url = f"https://geocodes.envia.com/zipcode/MX/{cp}"
        res = requests.get(url, timeout=5)
        if res.status_code == 200:
            data = res.json()
            if isinstance(data, list) and len(data) > 0:
                item = data[0]
                city = item.get("locality", "")
                state_info = item.get("state", {})
                state = ""
                if isinstance(state_info, dict):
                    state = state_info.get("code", {}).get("2digit", "")
                return city, state
    except:
        pass
    return "", ""

def app_cotizador():
    st.title("🚚 Cotizador de Envíos")
    
    # Obtener token de Envia
    token = st.secrets.get("ENVIA_TOKEN", "")
    if token:
        token = token.replace("Bearer ", "").strip()
        
    # Inicializar lista de paquetes en session_state
    if "packages_list" not in st.session_state:
        st.session_state.packages_list = [{
            "id": 0,
            "weight": 1.0,
            "length": 20,
            "width": 20,
            "height": 20,
            "amount": 1,
            "description": "manual",
            "search_txt": ""
        }]
        st.session_state.next_package_id = 1

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Origen")
        cp_o = st.text_input("CP Origen", value="89364")
        ciudad_o, estado_o = obtener_detalles_por_cp(cp_o)
        if ciudad_o and estado_o:
            st.caption(f"📍 {ciudad_o}, {estado_o}")
        else:
            estado_o = obtener_estado_por_cp(cp_o) or "TM"
            ciudad_o = "Tampico" if cp_o == "89364" else "Ciudad Origen"
            st.caption(f"📍 {ciudad_o}, {estado_o} (localizado localmente)")

    with col2:
        st.subheader("Destino")
        cp_d = st.text_input("CP Destino", value="")
        ciudad_d, estado_d = obtener_detalles_por_cp(cp_d) if cp_d else ("", "")
        if ciudad_d and estado_d:
            st.caption(f"📍 {ciudad_d}, {estado_d}")
        else:
            estado_d = obtener_estado_por_cp(cp_d)
            ciudad_d = "Ciudad Destino"
            if cp_d:
                st.caption(f"📍 {ciudad_d}, {estado_d} (localizado localmente)")

    st.markdown("---")
    
    # Cargar empaques si hay token
    paquetes = []
    if token:
        paquetes = obtener_paquetes_envia(token)

    st.subheader("📦 Lista de Paquetes")
    
    # Renderizar cada paquete en la lista
    for idx in range(len(st.session_state.packages_list)):
        if idx >= len(st.session_state.packages_list):
            break
        pkg = st.session_state.packages_list[idx]
        
        # Asegurar que cada paquete tenga un ID único
        if "id" not in pkg:
            pkg["id"] = idx
            if st.session_state.get("next_package_id", 1) <= idx:
                st.session_state.next_package_id = idx + 1
                
        pkg_id = pkg["id"]
        
        st.write(f"**Caja #{idx + 1}**")
        
        # Filtro y selección alineados en la misma fila (lado a lado)
        col_search, col_select = st.columns([1, 2])
        with col_search:
            filtro_txt = st.text_input("🔍 Buscar SKU/Nombre:", key=f"filtro_{pkg_id}", value=pkg.get("search_txt", "")).strip().lower()
            pkg["search_txt"] = filtro_txt
            
        paquetes_filtrados = _filtrar_paquetes(paquetes, filtro_txt)
        opciones, paquetes_dict = _opciones_paquetes(paquetes_filtrados, "Ingresar manualmente")
            
        def get_default_index(i_id=pkg_id, ops=opciones):
            for o in ops:
                if o in paquetes_dict:
                    p = paquetes_dict[o]
                    pkg_current = next((x for x in st.session_state.packages_list if x.get("id") == i_id), None)
                    if pkg_current and (float(p.get("weight", 1.0)) == float(pkg_current["weight"]) and
                        int(float(p.get("length", 20))) == int(pkg_current["length"]) and
                        int(float(p.get("width", 20))) == int(pkg_current["width"]) and
                        int(float(p.get("height", 20))) == int(pkg_current["height"])):
                        return ops.index(o)
            return 0
            
        with col_select:
            def al_cambiar_paquete(i_id=pkg_id):
                sel = st.session_state[f"sel_paquete_{i_id}"]
                pkg_current = next((x for x in st.session_state.packages_list if x.get("id") == i_id), None)
                if pkg_current:
                    if sel in paquetes_dict:
                        pkg_sel = paquetes_dict[sel]
                        w_val = float(pkg_sel.get("weight", 1.0))
                        l_val = int(float(pkg_sel.get("length", 20)))
                        w_dim = int(float(pkg_sel.get("width", 20)))
                        h_val = int(float(pkg_sel.get("height", 20)))
                        
                        pkg_current["weight"] = w_val
                        pkg_current["length"] = l_val
                        pkg_current["width"] = w_dim
                        pkg_current["height"] = h_val
                        pkg_current["description"] = pkg_sel.get("description") or pkg_sel.get("content") or "box"
                        
                        # Actualizar los estados de los widgets de Streamlit en session_state
                        st.session_state[f"weight_{i_id}"] = w_val
                        st.session_state[f"length_{i_id}"] = l_val
                        st.session_state[f"width_{i_id}"] = w_dim
                        st.session_state[f"height_{i_id}"] = h_val
                    else:
                        pkg_current["description"] = "manual"
            
            st.selectbox("Seleccionar empaque:", opciones, index=get_default_index(), key=f"sel_paquete_{pkg_id}", on_change=al_cambiar_paquete)

        # Inputs de dimensiones, peso, cantidad y botón eliminar alineados
        c_qty, c_weight, c_l, c_w, c_h, c_del = st.columns([1.5, 1.5, 1.5, 1.5, 1.5, 1])
        with c_qty:
            pkg["amount"] = st.number_input("Cantidad", min_value=1, value=int(pkg["amount"]), key=f"amount_{pkg_id}")
        with c_weight:
            pkg["weight"] = st.number_input("Peso (kg)", min_value=0.1, value=float(pkg["weight"]), step=0.1, key=f"weight_{pkg_id}")
        with c_l:
            pkg["length"] = st.number_input("Largo (cm)", min_value=1, value=int(pkg["length"]), key=f"length_{pkg_id}")
        with c_w:
            pkg["width"] = st.number_input("Ancho (cm)", min_value=1, value=int(pkg["width"]), key=f"width_{pkg_id}")
        with c_h:
            pkg["height"] = st.number_input("Alto (cm)", min_value=1, value=int(pkg["height"]), key=f"height_{pkg_id}")
        with c_del:
            st.write(" ")
            st.write(" ")
            if len(st.session_state.packages_list) > 1:
                def eliminar_paquete(i_id=pkg_id):
                    st.session_state.packages_list = [x for x in st.session_state.packages_list if x.get("id") != i_id]
                st.button("🗑️", key=f"del_{pkg_id}", on_click=eliminar_paquete)
        
        st.markdown("---")
        
    def agregar_paquete():
        st.session_state.packages_list.append({
            "id": st.session_state.next_package_id,
            "weight": 1.0,
            "length": 20,
            "width": 20,
            "height": 20,
            "amount": 1,
            "description": "manual",
            "search_txt": ""
        })
        st.session_state.next_package_id += 1
    st.button("➕ Agregar paquete", on_click=agregar_paquete)
    
    st.markdown("---")

    if st.button("Cotizar Todas las Paqueterías"):
        if not token:
            st.error("Falta el token de Envia en st.secrets (ENVIA_TOKEN).")
            return
        if not cp_d:
            st.error("Completa el CP de destino.")
            return

        # Lista de paqueterías a consultar
        paqueterias = ["afimex", "paquetexpress", "estafeta", "tresguerras", "fedex"]
        resultados_totales = []
        progress = st.progress(0)
        status = st.empty()
        
        for i, carrier in enumerate(paqueterias):
            status.text(f"Consultando {carrier.capitalize()}...")
            try:
                url = "https://api.envia.com/ship/rate/"
                headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
                
                # Consolidar paquetes para paqueterías que no soportan MPS consolidado nativo (como Estafeta, Tresguerras, Afimex)
                # Solo consolidamos si el peso total es menor o igual a 30 kg (límite estándar de peso por paquete individual)
                total_weight = sum(float(pkg.get("weight", 1.0)) * int(pkg.get("amount", 1)) for pkg in st.session_state.packages_list)
                if carrier in ["estafeta", "tresguerras", "afimex"] and len(st.session_state.packages_list) > 1 and total_weight <= 30.0:
                    max_length = max(int(pkg.get("length", 20)) for pkg in st.session_state.packages_list)
                    max_width = max(int(pkg.get("width", 20)) for pkg in st.session_state.packages_list)
                    max_height = max(int(pkg.get("height", 20)) for pkg in st.session_state.packages_list)
                    
                    packages_payload = [{
                        "type": "box",
                        "content": "box",
                        "amount": 1,
                        "declaredValue": 0,
                        "weight": total_weight,
                        "weightUnit": "KG",
                        "lengthUnit": "CM",
                        "dimensions": {
                            "length": max_length,
                            "width": max_width,
                            "height": max_height
                        }
                    }]
                else:
                    packages_payload = [{
                        "type": "box", 
                        "content": "box", 
                        "amount": int(pkg["amount"]), 
                        "declaredValue": 0,
                        "weight": float(pkg["weight"]), 
                        "weightUnit": "KG", 
                        "lengthUnit": "CM",
                        "dimensions": {
                            "length": int(pkg["length"]), 
                            "width": int(pkg["width"]), 
                            "height": int(pkg["height"])
                        }
                    } for pkg in st.session_state.packages_list]

                payload = {
                    "origin": {
                        "name": st.secrets.get("ORIGIN_NAME", "ARIZONE"),
                        "company": st.secrets.get("ORIGIN_COMPANY", "ARIZONE"),
                        "email": st.secrets.get("ORIGIN_EMAIL", "v@a.mx"),
                        "phone": st.secrets.get("ORIGIN_PHONE", "8330000000"),
                        "street": st.secrets.get("ORIGIN_STREET", "AV"),
                        "number": st.secrets.get("ORIGIN_NUMBER", "1"),
                        "district": st.secrets.get("ORIGIN_DISTRICT", "CENTRO"),
                        "city": ciudad_o, "state": estado_o, "country": "MX", "postalCode": str(cp_o)
                    },
                    "destination": {
                        "name": "CLIENTE", "company": "C", "email": "c@t.com", "phone": "8110000000",
                        "street": "C", "number": "1", "district": "CENTRO",
                        "city": ciudad_d, "state": estado_d, "country": "MX", "postalCode": str(cp_d)
                    },
                    "packages": packages_payload,
                    "shipment": {"type": 1, "carrier": carrier},
                    "settings": {"currency": "MXN"}
                }
                
                res_raw = requests.post(url, json=payload, headers=headers)
                data = res_raw.json()
                
                if "data" in data and data["data"]:
                    for r in data["data"]:
                        resultados_totales.append({
                            'Paquetería': r.get('carrierDescription', carrier.capitalize()),
                            'Servicio': r.get('serviceDescription', 'N/A'),
                            'Entrega': r.get('deliveryEstimate', 'N/A'),
                            'Costo ($)': r.get('totalPrice', 0)
                        })
                else:
                    # Si no hay datos, mostramos por qué falló esta paquetería específica
                    if "error" in data:
                        st.warning(f"Aviso {carrier.capitalize()}: {data['error']['message']}")
            except Exception as e:
                st.error(f"Error técnico consultando {carrier}: {e}")
            
            progress.progress((i + 1) / len(paqueterias))
        
        status.empty()
        progress.empty()

        if resultados_totales:
            df_view = pd.DataFrame(resultados_totales)
            st.success("Comparativa de tarifas generada:")
            st.dataframe(df_view.sort_values('Costo ($)'), use_container_width=True)
        else:
            st.warning("No se encontraron rutas disponibles en ninguna paquetería para estos datos.")

# ==========================================
# MÓDULO: CALCULADORA DE COMISIONES
# ==========================================

def app_calculadora():
    st.title("💰 Calculadora de Comisiones de Pago")
    st.markdown("Calcula cuánto recibes neto después de comisiones fijas y meses sin intereses.")

    datos_procesadores = {
        "OPENPAY GENERAL": {"fija": 2.90, "porcentajes": {0: 3.36, 3: 8.93, 6: 12.41, 9: 15.89, 12: 19.37}},
        "MERCADOPAGO GENERAL": {"fija": 4.64, "porcentajes": {0: 3.70, 3: 9.14, 6: 12.62, 9: 16.68, 12: 18.65}},
        "ECARTPAY GENERAL": {"fija": 4.29, "porcentajes": {0: 3.36, 3: 8.31, 6: 11.83, 9: 13.22, 12: 18.44}},
        "ECART AMEX": {"fija": 4.29, "porcentajes": {0: 4.06, 3: 7.83, 6: 11.31, 9: 13.63, 12: 15.95}}
    }

    st.sidebar.markdown("---")
    st.sidebar.header("Configuración de Venta")
    monto = st.sidebar.number_input("Monto de la venta ($)", min_value=1.0, value=1000.0, step=100.0)
    meses = st.sidebar.selectbox("Plazo en meses", options=[0, 3, 6, 9, 12])

    resultados = []
    for nombre, datos in datos_procesadores.items():
        pct = datos["porcentajes"][meses]
        fija = datos["fija"]
        com_var = monto * (pct / 100)
        total_com = com_var + fija
        neto = monto - total_com
        resultados.append({
            "Procesador": nombre, "% Comisión": f"{pct}%",
            "Comisión Var.": round(com_var, 2), "Comisión Fija": fija,
            "Total Com.": round(total_com, 2), "Recibes Neto": round(neto, 2)
        })

    df_res = pd.DataFrame(resultados)
    mejor = df_res.loc[df_res['Recibes Neto'].idxmax()]

    st.subheader("Resultados")
    c1, c2 = st.columns([1, 1])
    with c1:
        st.metric("Mejor Opción", mejor['Procesador'])
    with c2:
        st.metric("Neto Máximo a Recibir", f"${mejor['Recibes Neto']:,.2f}")
    
    st.markdown("---")
    st.subheader("Tabla Comparativa")
    st.dataframe(df_res.style.highlight_max(axis=0, subset=['Recibes Neto'], color='#90EE90'), use_container_width=True)

# ==========================================
# MÓDULO: CATÁLOGOS
# ==========================================

class CatalogoLista(FPDF):
    def __init__(self):
        super().__init__()
        try:
            self.add_font("ArialCustom", "B", FONT_BOLD_PATH)
            self.fuente_pdf = "ArialCustom"
        except: self.fuente_pdf = "Helvetica"

    def header(self):
        self.set_fill_color(227, 29, 43)
        self.polygon([(185, 0), (210, 0), (210, 25)], fill=True)
        self.set_font(self.fuente_pdf, 'B', 11); self.set_text_color(255, 255, 255)
        self.set_xy(198, 4); self.cell(10, 10, str(self.page_no()), align='C')
        self.set_text_color(50, 50, 50); self.set_font(self.fuente_pdf, 'B', 10); self.set_xy(10, 10)
        self.cell(0, 10, "CATALOGO PRODUCTOS 2026", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def añadir_producto(self, sku, nombre, url_img, almacen=""):
        if self.get_y() > 210: self.add_page()
        y_ini = self.get_y()
        try:
            res = requests.get(url_img, timeout=5)
            img = Image.open(BytesIO(res.content))
            if img.mode in ("RGBA", "P"): img = img.convert("RGB")
            self.image(img, x=10, y=y_ini + 5, w=85, h=60, keep_aspect_ratio=True)
        except: self.rect(10, y_ini + 5, 85, 60)
        
        cX = 105; self.set_xy(cX, y_ini + 6); self.set_font(self.fuente_pdf, 'B', 18); self.set_text_color(227, 29, 43)
        self.cell(0, 10, str(sku).upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_x(cX); self.set_font(self.fuente_pdf, 'B', 11); self.set_text_color(0,0,0)
        self.multi_cell(95, 5, str(nombre))
        
        
        self.set_x(cX); self.set_font(self.fuente_pdf, 'B', 7); self.set_text_color(100,100,100)
        self.cell(0, 5, f"Stock: {almacen}")
        self.set_y(y_ini + 75); self.set_draw_color(227, 29, 43); self.line(10, self.get_y(), 200, self.get_y()); self.ln(8)

def generar_pdf_3x3_original(df, imagen_fondo=None):
    output = BytesIO(); c = canvas.Canvas(output, pagesize=A4); width, height = A4
    f_reader = ImageReader(imagen_fondo) if imagen_fondo else None
    try: pdfmetrics.registerFont(TTFont('Arial-Bold', FONT_BOLD_PATH)); f_bold = "Arial-Bold"
    except: f_bold = "Helvetica-Bold"
    cols, rows, margin, padding = 3, 3, 1 * cm, 0.35 * cm
    cell_w, cell_h = (width - 2*margin)/cols, (height - 2*margin)/rows
    style_n = ParagraphStyle('N', fontSize=8, leading=9, textColor=colors.black, fontName=f_bold)
    for i, row in df.iterrows():
        idx = i % 9
        if idx == 0:
            if f_reader: c.drawImage(f_reader, 0, 0, width=width, height=height)
            else: c.setFillColor(colors.white); c.rect(0, 0, width, height, fill=1)
            c.setFillColor(colors.HexColor("#333333")); c.roundRect(0.8*cm, height-1.2*cm, 5.5*cm, 0.7*cm, 3, fill=1)
            c.setFillColor(colors.white); c.setFont(f_bold, 10); c.drawCentredString(3.55*cm, height-0.95*cm, "PRODUCTOS DISPONIBLES")
        col, fil = idx % cols, rows - 1 - (idx // cols)
        x_b, y_b = margin + (col * cell_w), margin + (fil * cell_h)
        c.setStrokeColor(colors.black); c.setLineWidth(0.4); c.setFillColor(colors.white); c.rect(x_b+3, y_b+3, cell_w-6, cell_h-6, fill=1, stroke=1)
        try:
            img = ImageReader(BytesIO(requests.get(row['IMAGEN']).content))
            c.drawImage(img, x_b+padding, y_b+padding+(cell_h*0.4), width=cell_w-(2*padding), height=cell_h*0.5, preserveAspectRatio=True, anchor='c')
        except: pass
        c.setFont(f_bold, 9); c.setFillColor(colors.black); c.drawString(x_b+padding, y_b+padding+(cell_h*0.35), str(row['Sku']))
        p = Paragraph(str(row['Nombre']), style_n); _, ph = p.wrap(cell_w-(2*padding), cell_h*0.3); p.drawOn(c, x_b+padding, y_b+padding+(cell_h*0.35)-ph-2)
        if (i+1) % 9 == 0: c.showPage()
    c.save(); return output.getvalue()

# ==========================================
# MÓDULO: GENERADOR DE LINKS DE PAGO
# ==========================================

def app_pagos():
    import base64

    # --- Leer credenciales desde secrets ---
    pub_key = st.secrets.get("ECARTPAY_PUBLIC_KEY", "")
    priv_key = st.secrets.get("ECARTPAY_PRIVATE_KEY", "")

    def obtener_jwt_token(es_sandbox):
        pub, priv = pub_key.strip(), priv_key.strip()
        combined = f"{pub}:{priv}"
        encoded = base64.b64encode(combined.encode('utf-8')).decode('utf-8')
        base_url = "https://sandbox.ecartpay.com" if es_sandbox else "https://ecartpay.com"
        headers = {'accept': 'application/json', 'authorization': f'Basic {encoded}'}
        try:
            response = requests.post(f"{base_url}/api/authorizations/token", headers=headers)
            return response.json().get("token") if response.status_code == 200 else None
        except:
            return None

    # --- Manejo de la lista de items en session_state ---
    if 'items_pago' not in st.session_state:
        st.session_state.items_pago = []

    st.title("💳 Generador de Links con Múltiples Ítems")

    if not pub_key or not priv_key:
        st.error("⚠️ Faltan las credenciales `ECARTPAY_PUBLIC_KEY` y/o `ECARTPAY_PRIVATE_KEY` en los secrets de la app.")
        st.stop()

    # Configurar modo sandbox internamente a través de secrets (Falso por defecto)
    modo_sandbox = st.secrets.get("ECARTPAY_SANDBOX", False)

    # Sidebar: opciones del módulo
    with st.sidebar:
        st.divider()
        if st.button("🗑️ Limpiar lista de productos"):
            st.session_state.items_pago = []

    # Datos Generales
    col_a, col_b = st.columns(2)
    with col_a:
        nombre_link = st.text_input("Nombre del Link / Referencia", value="Cotizacion Arizone")
        cliente = st.text_input("Nombre del Cliente", value="Cliente Arz")
    with col_b:
        moneda = st.selectbox("Moneda", ["MXN", "USD"])

    st.divider()

    # Sección para capturar items
    st.subheader("Añadir Productos")
    c1, c2, c3, c4 = st.columns([4, 1, 2, 1])
    with c1:
        in_name = st.text_input("Nombre del producto/servicio")
    with c2:
        in_qty = st.number_input("Cantidad", min_value=1, value=1)
    with c3:
        in_price = st.number_input("Precio Unitario", min_value=0.0, step=0.1)
    with c4:
        st.write(" ")
        if st.button("➕ Añadir"):
            if in_name and in_price > 0:
                st.session_state.items_pago.append({
                    "name": in_name,
                    "quantity": int(in_qty),
                    "price": float(in_price)
                })

    # Tabla de items
    if st.session_state.items_pago:
        st.write("### Resumen de la Orden")
        st.table(st.session_state.items_pago)
        total_acumulado = sum(i['quantity'] * i['price'] for i in st.session_state.items_pago)
        st.write(f"**Total a cobrar: {total_acumulado:,.2f} {moneda}**")

        msi_seleccionados = []
        if moneda == "MXN":
            st.write("---")
            st.subheader("📅 Configuración de Meses Sin Intereses (MSI)")
            ofrecer_msi = st.checkbox("Ofrecer Meses Sin Intereses para esta venta", value=False)
            if ofrecer_msi:
                c_msi1, c_msi2, c_msi3 = st.columns(3)
                with c_msi1:
                    msi_3 = st.checkbox("3 meses", value=True)
                with c_msi2:
                    msi_6 = st.checkbox("6 meses", value=True)
                with c_msi3:
                    msi_9 = st.checkbox("9 meses", value=True)
                
                if msi_3: msi_seleccionados.append(3)
                if msi_6: msi_seleccionados.append(6)
                if msi_9: msi_seleccionados.append(9)
            st.write("---")

        if st.button("🚀 Generar Link de Pago con estos Items"):
            jwt = obtener_jwt_token(modo_sandbox)
            if jwt:
                base_url = "https://sandbox.ecartpay.com" if modo_sandbox else "https://ecartpay.com"
                payload = {
                    "name": nombre_link,
                    "first_name": cliente,
                    "currency": moneda,
                    "start_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "quantity_uses": -1,
                    "items": st.session_state.items_pago,
                    "shipping_address": {
                        "first_name": cliente,
                        "last_name": "N/A",
                        "address1": "Calle Limite Sur 412",
                        "country": {"code": "MX", "name": "Mexico"},
                        "state": {"code": "TM"},
                        "city": "Tampico",
                        "postal_code": "89364",
                        "phone": "8330000000"
                    }
                }
                if msi_seleccionados:
                    payload["installments_information"] = [
                        {"quantity": int(m), "fixed_installments": False}
                        for m in msi_seleccionados
                    ]
                with st.spinner("Creando link de pago..."):
                    res = requests.post(
                        f"{base_url}/api/templates",
                        headers={'Authorization': jwt, 'Content-Type': 'application/json'},
                        json=payload
                    )
                    if res.status_code in [200, 201]:
                        data = res.json()
                        url_final = data.get("payment_link")
                        if url_final:
                            st.success("¡Link generado exitosamente!")
                            st.code(url_final)
                            st.link_button("Abrir Pantalla de Pago", url_final)
                    else:
                        st.error(f"Error {res.status_code}: {res.text}")
            else:
                st.error("No se pudo autenticar con EcartPay. Verifica las credenciales en secrets.")
    else:
        st.info("Agrega al menos un producto para generar el link.")


# ==========================================
# MÓDULO MODIFICADO: COTIZAR PRIMERO, SELECCIONAR Y EMITIR DESPUÉS
# ==========================================
# ==========================================
# MÓDULO: CONSULTA SKU / SICAR BI
# ==========================================

def _get_sicar_engine(db_choice):
    try:
        prefix = "arizone" if "Arizone" in db_choice else "josivna"
        user = st.secrets[f"{prefix}_user"]
        password = st.secrets[f"{prefix}_password"]
        host = st.secrets[f"{prefix}_host"]
        port = st.secrets.get(f"{prefix}_port", 3306)
        return create_engine(f"mysql+mysqlconnector://{user}:{password}@{host}:{port}/", pool_pre_ping=True)
    except Exception as e:
        st.error(f"Error conexión: {e}")
        return None

@st.cache_data(ttl=600)
def _descubrir_esquema(_engine, db_choice):
    for schema in ["sicar", "SICAR"]:
        try:
            with _engine.connect() as conn:
                conn.execute(text(f"SELECT 1 FROM {schema}.cliente LIMIT 1"))
            return schema
        except Exception:
            continue
    return "sicar"

def _ejecutar_consulta_sicar(engine, esquema, query_template):
    try:
        final_query = query_template.replace("{db}", esquema)
        return pd.read_sql(final_query, engine)
    except Exception as e:
        st.sidebar.error(f"Error SQL: {e}")
        return pd.DataFrame()

@st.cache_data(ttl=300)
def _cargar_clientes_sicar(_engine, db_choice, esquema_act):
    df = _ejecutar_consulta_sicar(_engine, esquema_act, "SELECT nombre FROM {db}.cliente WHERE status = 1 ORDER BY nombre ASC")
    return ["Selecciona cliente..."] + df["nombre"].tolist() if not df.empty else ["Sin clientes"]

def app_consulta_sku():
    db_seleccionada = st.sidebar.selectbox("Base de Datos:", ["Database Arizone", "Database Josivna"], key="sicar_db")
    engine = _get_sicar_engine(db_seleccionada)
    if not engine:
        return

    esquema = _descubrir_esquema(engine, db_seleccionada)
    lista_clientes = _cargar_clientes_sicar(engine, db_seleccionada, esquema)

    st.sidebar.divider()
    modo = st.sidebar.radio("Pantalla:", ["Historial por SKU", "Reporte de ventas por Cliente"], key="sicar_modo")

    with st.sidebar:
        st.divider()
        col1, col2 = st.columns(2)
        inicio_dt = col1.date_input("Desde", datetime.now() - timedelta(days=365), key="sicar_desde")
        fin_dt = col2.date_input("Hasta", datetime.now(), key="sicar_hasta")
        inicio = f"{inicio_dt} 00:00:00"
        fin = f"{fin_dt} 23:59:59"
        cliente_sel = st.selectbox("Selecciona Cliente:", lista_clientes, key="sicar_cliente") if modo != "Historial por SKU" else None

    def obtener_ventas_totales(cliente=None):
        dfs = []
        for tipo, tabla, id_col in [("VENTA (T)", "ticket", "tic_id"), ("VENTA (N)", "nota", "not_id")]:
            alias = tabla[0]
            q = (
                f"SELECT v.fecha, '{tipo}' as TIPO, c.nombre as CLIENTE, TRIM(dv.clave) as clave, "
                f"dv.descripcion, dv.cantidad, dv.PrecioCompra as COSTO_U, dv.PrecioCon as VENTA_U, "
                f"dv.ImporteCompra as TOTAL_C, dv.ImporteCon as TOTAL_V "
                f"FROM {{db}}.venta v "
                f"INNER JOIN {{db}}.detallev dv ON v.ven_id = dv.ven_id "
                f"INNER JOIN {{db}}.{tabla} {alias} ON v.{id_col} = {alias}.{id_col} "
                f"INNER JOIN {{db}}.cliente c ON {alias}.cli_id = c.cli_id "
                f"WHERE v.status = 1 AND v.fecha BETWEEN '{inicio}' AND '{fin}'"
            )
            if cliente:
                q += f" AND c.nombre = '{cliente}'"
            dfs.append(_ejecutar_consulta_sicar(engine, esquema, q))

        if all(df.empty for df in dfs):
            return pd.DataFrame()

        return pd.concat(dfs).sort_values("fecha", ascending=False)

    def obtener_devoluciones(cliente=None):
        q = f"""
        SELECT nc.fecha, 'DEVOLUCION' as TIPO, c.nombre as CLIENTE, dn.clave, dn.descripcion, dn.cantidad,
        dn.PrecioCompra as COSTO_U, dn.PrecioCon as VENTA_U, dn.ImporteCompra as TOTAL_C, dn.ImporteCon as TOTAL_V
        FROM {{db}}.notacredito nc
        INNER JOIN {{db}}.detallen dn ON nc.ncr_id = dn.ncr_id
        LEFT JOIN {{db}}.ticket t ON nc.tic_id = t.tic_id
        LEFT JOIN {{db}}.nota n ON nc.not_id = n.not_id
        LEFT JOIN {{db}}.cliente c ON (t.cli_id = c.cli_id OR n.cli_id = c.cli_id)
        WHERE nc.status = 1 AND nc.fecha BETWEEN '{inicio}' AND '{fin}'
        """
        if cliente:
            q += f" AND c.nombre = '{cliente}'"
        df_dev = _ejecutar_consulta_sicar(engine, esquema, q)
        return df_dev.sort_values("fecha", ascending=False) if not df_dev.empty else df_dev

    def obtener_historial_completo_sku(sku, f_inicio, f_fin):
        df_stock = _ejecutar_consulta_sicar(engine, esquema, f"SELECT existencia FROM {{db}}.articulo WHERE TRIM(clave) = '{sku}' AND status = 1")
        current_stock = float(df_stock.iloc[0]["existencia"]) if not df_stock.empty else 0.0

        q = f"""
        -- 1. Compras Directas (Entrada)
        SELECT 
            c.fecha AS fecha,
            'ENTRADA' AS TIPO,
            'Compra Directa' AS CONCEPTO,
            COALESCE(p.nombre, 'PROVEEDOR DESCONOCIDO') AS DETALLE,
            '' AS VentId,
            COALESCE(c.comentario, '') AS Comentario,
            d.cantidad AS cantidad
        FROM {{db}}.compra c
        INNER JOIN {{db}}.detallec d ON c.com_id = d.com_id
        INNER JOIN {{db}}.articulo art ON d.art_id = art.art_id
        LEFT JOIN {{db}}.proveedor p ON c.pro_id = p.pro_id
        WHERE c.status = 1 
          AND art.status = 1
          AND TRIM(d.clave) = '{sku}'

        UNION ALL

        -- 2. Ajustes Positivos de Stock (Entrada)
        SELECT 
            aj.fecha AS fecha,
            'ENTRADA' AS TIPO,
            'Ajuste Positivo' AS CONCEPTO,
            COALESCE(aj.comentario, 'Ajuste de Stock') AS DETALLE,
            '' AS VentId,
            COALESCE(aj.comentario, '') AS Comentario,
            aja.diferencia AS cantidad
        FROM {{db}}.ajusteinventario aj
        INNER JOIN {{db}}.ajusteinventarioarticulo aja ON aj.ain_id = aja.ain_id
        INNER JOIN {{db}}.articulo art ON aja.art_id = art.art_id
        WHERE aja.diferencia > 0 
          AND art.status = 1
          AND TRIM(art.clave) = '{sku}'

        UNION ALL

        -- 3. Devoluciones de Clientes (Entrada)
        SELECT 
            nc.fecha AS fecha,
            'ENTRADA' AS TIPO,
            'Devolución Cliente' AS CONCEPTO,
            COALESCE(cli.nombre, 'CLIENTE DESCONOCIDO') AS DETALLE,
            '' AS VentId,
            COALESCE(nc.comentario, '') AS Comentario,
            dn.cantidad AS cantidad
        FROM {{db}}.notacredito nc
        INNER JOIN {{db}}.detallen dn ON nc.ncr_id = dn.ncr_id
        INNER JOIN {{db}}.articulo art ON dn.art_id = art.art_id
        LEFT JOIN {{db}}.ticket t ON nc.tic_id = t.tic_id
        LEFT JOIN {{db}}.nota n ON nc.not_id = n.not_id
        LEFT JOIN {{db}}.cliente cli ON (t.cli_id = cli.cli_id OR n.cli_id = cli.cli_id)
        WHERE nc.status = 1 
          AND art.status = 1
          AND TRIM(dn.clave) = '{sku}'

        UNION ALL

        -- 4. Ventas (Tickets y Notas) (Salida)
        SELECT 
            v.fecha AS fecha,
            'SALIDA' AS TIPO,
            CASE 
                WHEN v.tic_id IS NOT NULL THEN 'Venta (Ticket)'
                ELSE 'Venta (Nota)'
            END AS CONCEPTO,
            COALESCE(cli.nombre, 'CLIENTE DESCONOCIDO') AS DETALLE,
            CAST(v.ven_id AS CHAR) AS VentId,
            COALESCE(v.comentario, '') AS Comentario,
            dv.cantidad AS cantidad
        FROM {{db}}.venta v
        INNER JOIN {{db}}.detallev dv ON v.ven_id = dv.ven_id
        INNER JOIN {{db}}.articulo art ON dv.art_id = art.art_id
        LEFT JOIN {{db}}.ticket t ON v.tic_id = t.tic_id
        LEFT JOIN {{db}}.nota n ON v.not_id = n.not_id
        LEFT JOIN {{db}}.cliente cli ON (t.cli_id = cli.cli_id OR n.cli_id = cli.cli_id)
        WHERE v.status = 1 
          AND art.status = 1
          AND (t.tic_id IS NOT NULL OR n.not_id IS NOT NULL)
          AND TRIM(dv.clave) = '{sku}'

        UNION ALL

        -- 5. Ajustes Negativos / Mermas (Salida)
        SELECT 
            aj.fecha AS fecha,
            'SALIDA' AS TIPO,
            'Ajuste Negativo (Merma)' AS CONCEPTO,
            COALESCE(aj.comentario, 'Ajuste de Stock') AS DETALLE,
            '' AS VentId,
            COALESCE(aj.comentario, '') AS Comentario,
            ABS(aja.diferencia) AS cantidad
        FROM {{db}}.ajusteinventario aj
        INNER JOIN {{db}}.ajusteinventarioarticulo aja ON aj.ain_id = aja.ain_id
        INNER JOIN {{db}}.articulo art ON aja.art_id = art.art_id
        WHERE aja.diferencia < 0 
          AND art.status = 1
          AND TRIM(art.clave) = '{sku}'

        UNION ALL

        -- 6. Traspasos Salientes (Salida)
        SELECT 
            COALESCE(t.fechaApl, t.fecha) AS fecha,
            'SALIDA' AS TIPO,
            'Traspaso Saliente' AS CONCEPTO,
            CONCAT('Hacia: ', COALESCE(t.aliasDes, 'DESTINO DESCONOCIDO')) AS DETALLE,
            '' AS VentId,
            COALESCE(t.comentario, '') AS Comentario,
            dt.cantidad AS cantidad
        FROM {{db}}.traspaso t
        INNER JOIN {{db}}.detallet dt ON t.tra_id = dt.tra_id
        INNER JOIN {{db}}.articulo art ON dt.art_id = art.art_id
        WHERE t.fechaCan IS NULL 
          AND art.status = 1
          AND TRIM(dt.clave) = '{sku}'
        """

        df = _ejecutar_consulta_sicar(engine, esquema, q)
        if df.empty:
            return df

        df = df.sort_values("fecha", ascending=False).reset_index(drop=True)

        stock_after = []
        stock_before = []
        running_stock = current_stock

        for _, row in df.iterrows():
            qty = float(row['cantidad'])
            tipo = row['TIPO']

            sa = running_stock
            if tipo == 'ENTRADA':
                sb = sa - qty
            else:
                sb = sa + qty

            stock_after.append(sa)
            stock_before.append(sb)
            running_stock = sb

        df['Stock Previo'] = stock_before
        df['Stock Resultante'] = stock_after

        df['fecha_dt'] = pd.to_datetime(df['fecha'])
        f_ini_dt = pd.to_datetime(f_inicio)
        f_fin_dt = pd.to_datetime(f_fin)
        df_filtered = df[(df['fecha_dt'] >= f_ini_dt) & (df['fecha_dt'] <= f_fin_dt)].copy()
        df_filtered = df_filtered.drop(columns=['fecha_dt'])

        return df_filtered.sort_values("fecha", ascending=False)

    if modo == "Historial por SKU":
        st.header(f"🔍 SKU - {db_seleccionada}")
        sku_input = st.sidebar.text_input("Ingresa SKU:", key="sicar_sku").upper().strip()
        if sku_input:
            df_historial = obtener_historial_completo_sku(
                sku=sku_input,
                f_inicio=inicio,
                f_fin=fin
            )

            if not df_historial.empty:
                detalles = sorted(df_historial["DETALLE"].dropna().unique().tolist())
                detalle_sel = st.multiselect("Filtrar por DETALLE (cliente / proveedor):", options=detalles, default=detalles, key="sicar_filtro_detalle")
                df_historial = df_historial[df_historial["DETALLE"].isin(detalle_sel)]

                if df_historial.empty:
                    st.info("No hay registros para los DETALLE seleccionados.")
                else:
                    total_entradas = df_historial[df_historial["TIPO"] == "ENTRADA"]["cantidad"].sum()
                    total_salidas = df_historial[df_historial["TIPO"] == "SALIDA"]["cantidad"].sum()
                    balance_neto = total_entradas - total_salidas

                    col1, col2, col3 = st.columns(3)
                    col1.metric("Total Entradas", f"{total_entradas:,.2f}")
                    col2.metric("Total Salidas", f"{total_salidas:,.2f}")
                    col3.metric("Balance Neto (Stock)", f"{balance_neto:,.2f}")

                    st.divider()
                    st.dataframe(df_historial, use_container_width=True, hide_index=True)
            else:
                st.info("No se encontraron registros para este SKU en el periodo seleccionado.")

    elif modo == "Reporte de ventas por Cliente" and cliente_sel != "Selecciona cliente...":
        df_ventas = obtener_ventas_totales(cliente=cliente_sel)
        df_devs = obtener_devoluciones(cliente=cliente_sel)

        st.header(f"📊 Reporte Financiero - {cliente_sel}")

        v_n = df_ventas["TOTAL_V"].sum() if not df_ventas.empty else 0.0
        c_n = df_ventas["TOTAL_C"].sum() if not df_ventas.empty else 0.0
        d_v = df_devs["TOTAL_V"].sum() if not df_devs.empty else 0.0
        d_c = df_devs["TOTAL_C"].sum() if not df_devs.empty else 0.0

        total_v = v_n - d_v
        total_c = c_n - d_c

        col1, col2, col3 = st.columns(3)
        col1.metric("Venta Neta (Ventas - Dev)", f"${total_v:,.2f}")
        col2.metric("Costo Neto", f"${total_c:,.2f}")
        col3.metric("Utilidad", f"${total_v - total_c:,.2f}")

        # --- Tabla única: ventas en positivo y devoluciones en negativo ---
        df_devs_neg = df_devs.copy()
        if not df_devs_neg.empty:
            for _col in ["cantidad", "TOTAL_C", "TOTAL_V"]:
                if _col in df_devs_neg.columns:
                    df_devs_neg[_col] = -df_devs_neg[_col]
        df_mov = pd.concat([df_ventas, df_devs_neg]).sort_values("fecha", ascending=False) if (not df_ventas.empty or not df_devs_neg.empty) else pd.DataFrame()

        st.subheader("🛒 Ventas y Devoluciones")
        if not df_mov.empty:
            fila_total = {c: "" for c in df_mov.columns}
            fila_total.update({"TIPO": "TOTAL", "descripcion": "TOTAL"})
            for _col in ["cantidad", "TOTAL_C", "TOTAL_V"]:
                if _col in df_mov.columns:
                    fila_total[_col] = df_mov[_col].sum()
            df_mostrar = pd.concat([df_mov, pd.DataFrame([fila_total])], ignore_index=True)
            st.dataframe(df_mostrar, use_container_width=True, hide_index=True)
        else:
            st.info("No se encontraron ventas ni notas de crédito para este cliente en el periodo seleccionado.")


# ==========================================
# NAVEGACIÓN Y CONTROL
# ==========================================

menu = st.sidebar.selectbox("Módulo:", ["Suite ARIZONE 2026", "Calculadora de Comisiones", "Cotizador Envia", "Generador de Pagos", "Consulta SKU (SICAR BI)"])

if menu == "Calculadora de Comisiones":
    app_calculadora()
elif menu == "Cotizador Envia":
    app_cotizador()
elif menu == "Generador de Pagos":
    app_pagos()
elif menu == "Consulta SKU (SICAR BI)":
    app_consulta_sku()
else:
    st.sidebar.title("Herramientas ARIZONE")
    opc = st.sidebar.radio("Herramienta:", ["Inicio", "Catálogo Lista", "Catálogo 3x3 Pro"])
    
    if opc == "Inicio":
        st.title("Suite Arizone")
        st.success("Bienvenido. Usa el menú lateral para subir tu base de datos.")
    else:
        file = st.file_uploader("Sube Excel o CSV", type=['csv', 'xlsx'])
        bg = None
        if opc == "Catálogo 3x3 Pro":
            u = st.file_uploader("Fondo"); bg = BytesIO(u.read()) if u else None
        
        if file:
            try:
                df = pd.read_csv(file) if file.name.endswith('.csv') else pd.read_excel(file)
                # Normalizar nombres de columnas
                df.columns = [str(c).strip() for c in df.columns]
                
                mapeo_columnas = {}
                for col in df.columns:
                    col_lower = col.lower()
                    if col_lower == 'sku':
                        mapeo_columnas[col] = 'Sku'
                    elif col_lower in ['nombre', 'name']:
                        mapeo_columnas[col] = 'Nombre'
                    elif col_lower in ['imagen', 'img', 'image']:
                        mapeo_columnas[col] = 'IMAGEN'
                    elif col_lower in ['precio 1', 'precio', 'price']:
                        mapeo_columnas[col] = 'PRECIO 1'
                    elif col_lower in ['almacen', 'stock', 'almacén']:
                        mapeo_columnas[col] = 'Almacen'
                
                df = df.rename(columns=mapeo_columnas)
                
                # Validar columnas requeridas
                columnas_requeridas = ['Sku', 'Nombre', 'IMAGEN']
                columnas_faltantes = [c for c in columnas_requeridas if c not in df.columns]
                
                if columnas_faltantes:
                    st.error(f"⚠️ El archivo no contiene las columnas necesarias: {', '.join(columnas_faltantes)}. Asegúrate de que las columnas tengan nombres similares a: Sku, Nombre, Imagen.")
                else:
                    st.success("✅ Archivo cargado y validado correctamente.")
                    st.write("Vista previa de los datos:")
                    st.dataframe(df.head(3), use_container_width=True)
                    
                    if st.button("Generar Todo"):
                        if opc == "Catálogo Lista":
                            pdf = CatalogoLista(); pdf.add_page()
                            for _, r in df.iterrows(): pdf.añadir_producto(r['Sku'], r['Nombre'], r['IMAGEN'], r.get('Almacen',''))
                            st.download_button("Bajar Lista PDF", bytes(pdf.output()), "Lista.pdf")
                        elif opc == "Catálogo 3x3 Pro":
                            st.download_button("Bajar 3x3 PDF", generar_pdf_3x3_original(df, bg), "3x3_Pro.pdf")
            except Exception as e:
                st.error(f"Error al procesar el archivo: {e}")
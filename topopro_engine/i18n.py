"""Textos de la interfaz del motor en inglés y portugués.

La clave es el propio texto en español: lo que no esté traducido se muestra en
español. El idioma es el de toda la suite (lo elige el instalador).
"""
from __future__ import annotations

import re

from topopro_i18n import current_language, make_translator

_EN = {
    # ---- monitores y botones principales
    "PREVIEW": "PREVIEW", "PROGRAMA": "PROGRAM", "CORTE": "CUT", "FUNDIDO": "FADE", "EFECTO": "EFFECT",
    "Transición del botón EFECTO; dura lo mismo que el fundido": "Transition of the EFFECT button; lasts as long as the fade",
    "Volumen maestro": "Master volume", "Sin entrada en preview": "No input in preview",
    "Volver al inicio": "Back to start", "Repetir": "Loop", "Editar lista": "Edit list", "Editar capas": "Edit layers",
    "Editar lista...": "Edit list...", "Editar capas...": "Edit layers...",
    "Chroma": "Chroma", "Chroma key de la entrada en preview": "Chroma key of the input in preview",
    "＋ Agregar entrada": "＋ Add input", "SALIDAS": "OUTPUTS", "AUDIO": "AUDIO", "⚙ Configurar": "⚙ Settings",
    "Salida a pantalla completa (Esc la cierra)": "Full screen output (Esc closes it)",
    "Pantalla: apagada": "Screen: off", "Pantalla {n} ({w}x{h})": "Screen {n} ({w}x{h})",
    "Salida NDI® del programa.": "NDI® output of the program.",
    "Ver las entradas como lista (sin miniaturas, menos consumo)": "Show inputs as a list (no thumbnails, lighter)",
    "Stinger: {name}, corte a {ms} ms": "Stinger: {name}, cut at {ms} ms",
    "Sin video: clic para elegirlo": "No video: click to choose one",
    "apagada": "off", "activo": "active", "iniciando": "starting", "detenido": "stopped", "error": "error",
    "activo, {n} cuadros perdidos": "active, {n} dropped frames",
    "Reiniciar": "Restart", "Reproducir / pausa": "Play / pause",
    "Siguiente de la lista (con su transición)": "Next in the list (with its transition)",
    "Mezclador de audio": "Audio mixer", "Volumen (100 = original)": "Volume (100 = original)",
    "Silenciar la entrada": "Mute the input",
    # ---- menú de entradas
    "Video": "Video", "Lista de videos": "Video list", "Imagen": "Image", "Título (archivo HTML)": "Title (HTML file)",
    "Navegador web (URL): ticker y títulos": "Web browser (URL): ticker and titles", "Stream (URL)": "Stream (URL)",
    "Cámara o capturadora": "Camera or capture card", "NDI® (fuente de la red)": "NDI® (network source)",
    "Color": "Color", "Pantalla dividida / PiP": "Split screen / PiP", "Set virtual": "Virtual set",
    # ---- tipos de entrada
    "VIDEO": "VIDEO", "LISTA": "LIST", "IMAGEN": "IMAGE", "COLOR": "COLOR", "TÍTULO": "TITLE",
    "COMPOSICIÓN": "COMPOSITION", "vacía": "empty", "ERROR": "ERROR",
    "Overlay {n}: superpone esta entrada sobre el programa": "Overlay {n}: puts this input over the program",
    "Quitar la entrada": "Remove input",
    # ---- archivos
    "Video y audio": "Video and audio", "Imágenes": "Images", "Títulos HTML": "HTML titles",
    "Video con transparencia": "Video with transparency", "Todos": "All files",
    "Agregar video": "Add video", "Videos de la lista": "List videos", "Agregar imagen": "Add image",
    "Agregar título": "Add title", "Lista": "List", "Título / ticker": "Title / ticker",
    "URL de la página (por ejemplo, la del ticker de TopoPro Titles):": "Page URL (for example, the TopoPro Titles ticker):",
    "Stream de entrada": "Input stream", "URL (srt://, udp://, rtmp://, http://...):": "URL (srt://, udp://, rtmp://, http://...):",
    "No se pudo agregar la entrada:\n{error}": "Could not add the input:\n{error}",
    "No se encontró ninguna cámara ni capturadora en esta PC.": "No camera or capture card was found on this PC.",
    "Dispositivo de video:": "Video device:", "Audio:": "Audio:", "(sin audio)": "(no audio)",
    "Entrada NDI®": "NDI® input", "Fuente NDI (o escribí su nombre):": "NDI source (or type its name):",
    "Para recibir NDI hay que instalar el NDI Runtime (o NDI Tools), gratis desde":
        "To receive NDI you need to install the NDI Runtime (or NDI Tools), free from",
    # ---- lista
    "Lista - {title}": "List - {title}", "＋ Agregar archivos": "＋ Add files", "Quitar": "Remove",
    "Repetir la lista": "Loop the list", "Paso de un video al siguiente": "Change from one video to the next",
    "Corte": "Cut", "Agregar a la lista": "Add to the list",
    "Duración de la transición; empieza ese tiempo antes de que termine el video":
        "Transition length; it starts that long before the video ends",
    # ---- composición
    "Composición": "Composition", "Nombre": "Name", "Elegir una disposición...": "Choose a layout...",
    "Disposición": "Layout", "Capa": "Layer", "Entrada": "Input", "Ancho": "Width", "Alto": "Height",
    "Encuadre": "Framing", "Capa visible": "Visible layer", "(sin entrada)": "(no input)",
    "Rellenar (recorta)": "Fill (crops)", "Entera (con bandas)": "Whole (with bars)",
    "Dos lados": "Side by side", "Dos lados con margen": "Side by side with margin",
    "PiP abajo a la derecha": "PiP bottom right", "PiP abajo a la izquierda": "PiP bottom left",
    "PiP arriba a la derecha": "PiP top right", "Uno grande y dos chicos": "One big and two small",
    "Tres columnas": "Three columns", "Cuatro cuadros": "Four boxes",
    # ---- chroma y set virtual
    "Chroma key - {title}": "Chroma key - {title}", "Activar": "Enable", "Color clave": "Key color",
    "Tolerancia": "Tolerance", "Suavizado del borde": "Edge softness", "Quitar reflejo": "Spill removal",
    "Fondo del set (imagen)": "Set background (image)", "Cámara o video con fondo verde": "Camera or green screen video",
    "Frente, opcional (PNG con transparencia)": "Foreground, optional (PNG with transparency)",
    "Ubicación de la cámara": "Camera position",
    "Activar el chroma key en la cámara (verde; se ajusta después con el botón Chroma)":
        "Enable chroma key on the camera (green; adjust it later with the Chroma button)",
    "Hacen falta la imagen de fondo y una entrada para la cámara.":
        "A background image and an input for the camera are required.",
    # ---- transiciones
    "Fundido": "Fade", "Barrido →": "Wipe →", "Barrido ←": "Wipe ←", "Barrido ↓": "Wipe ↓", "Barrido ↑": "Wipe ↑",
    "Deslizar ←": "Slide ←", "Deslizar →": "Slide →", "Deslizar ↑": "Slide ↑", "Deslizar ↓": "Slide ↓", "Zoom": "Zoom",
    # ---- configuración
    "Salidas y configuración": "Outputs and settings", "Calidad del stream": "Stream quality",
    "srt://ip:puerto   rtmp://servidor/app/clave   rtmps://...   udp://ip:puerto?pkt_size=1316":
        "srt://ip:port   rtmp://server/app/key   rtmps://...   udp://ip:port?pkt_size=1316",
    "Destino del stream": "Stream destination", "Bitrate de video (kbps)": "Video bitrate (kbps)",
    "Original": "Original", "Tamaño de codificación": "Encoding size", "Bitrate de audio (kbps)": "Audio bitrate (kbps)",
    "Codificador de video (H264)": "Video encoder (H264)", "Perfil": "Profile", "Nivel": "Level", "Preset": "Preset",
    "Auto": "Auto", "Recorta el programa, centrado, a la proporción elegida": "Crops the program, centered, to the chosen aspect ratio",
    "Proporción / recorte": "Aspect ratio / crop", " segundos": " seconds", "Cuadro clave cada": "Keyframe every",
    "Hilos": "Threads", "CBR estricto": "Strict CBR", "Rellena el flujo para que el bitrate no baje del pedido":
        "Pads the stream so the bitrate never drops below the target",
    "NAL CBR": "NAL CBR", "Señaliza el flujo como CBR (HRD); lo piden algunos servidores y enlaces SRT/UDP":
        "Signals the stream as CBR (HRD); some servers and SRT/UDP links require it",
    "Cuadros clave alineados": "Aligned keyframes",
    "Cuadros clave a intervalo fijo, sin agregar otros en los cambios de escena":
        "Keyframes at a fixed interval, without extra ones on scene changes",
    "opcional; si incluye -c:v, reemplaza al codificador elegido": "optional; if it includes -c:v, it replaces the chosen encoder",
    "Parámetros FFmpeg": "FFmpeg parameters", "Motor": "Engine", "Nombre NDI®": "NDI® name",
    "NDI® es una marca registrada de Vizrt NDI AB.": "NDI® is a registered trademark of Vizrt NDI AB.",
    "Más información y descarga del NDI Runtime:": "More information and NDI Runtime download:",
    "Formato de video": "Video format", "127.0.0.1:8088   (0.0.0.0:8088 = todas las placas de red)":
        "127.0.0.1:8088   (0.0.0.0:8088 = all network adapters)",
    "API HTTP, IP:puerto": "HTTP API, IP:port", "Stingers": "Stingers",
    "Video con transparencia (MOV ProRes 4444 o Animation). El corte es el momento en que\n"
    "la animación tapa la pantalla: ahí el motor cambia de entrada por debajo.\n"
    "Con \"Crear...\" armás uno con tu logo, tu texto y tus colores.":
        "Video with transparency (MOV ProRes 4444 or Animation). The cut is the moment when\n"
        "the animation covers the screen: that is when the engine switches inputs underneath.\n"
        "With \"Create...\" you can make one with your logo, your text and your colors.",
    "Video del stinger": "Stinger video", "Crear...": "Create...",
    "Armar este stinger con tu logo, texto y colores": "Make this stinger with your logo, text and colors",
    "corte a ": "cut at ", "Stinger {n}": "Stinger {n}",
    "Esta PC no pudo abrir el codificador {name}.\nRevisá la placa de video y sus drivers, o elegí otro.":
        "This PC could not open the {name} encoder.\nCheck the graphics card and its drivers, or choose another one.",
    "Para aplicar el cambio hay que reiniciar el motor.\n"
    "La salida al aire se corta unos segundos y vuelve con las mismas entradas;\n"
    "el stream y la grabación hay que iniciarlos de nuevo.\n\n¿Reiniciar ahora?":
        "The engine has to restart to apply the change.\n"
        "The on-air output stops for a few seconds and comes back with the same inputs;\n"
        "streaming and recording have to be started again.\n\nRestart now?",
    # ---- stingers
    "Stinger {n} con tu logo": "Stinger {n} with your logo", "Estilo": "Style", "Logo de TopoPro": "TopoPro logo",
    "Mejor un PNG con fondo transparente": "Ideally a PNG with a transparent background",
    "Logo": "Logo", "vacío: solo el logo": "empty: logo only", "en el color 3": "in color 3",
    "Texto / destacado": "Text / highlight", "Tomar del logo": "Take from logo", "Colores": "Colors",
    "Con sonido": "With sound", "Fondo del panel": "Panel background", "Crear stinger": "Create stinger",
    "No se pudo abrir el logo.": "Could not open the logo.", "No se puede abrir el logo": "Cannot open the logo",
    "No se pudo abrir el logo elegido.": "Could not open the chosen logo.",
    "el generador se cerró sin terminar": "the generator closed before finishing",
    "No se pudo crear el stinger:\n{error}": "Could not create the stinger:\n{error}",
    "Franjas diagonales": "Diagonal stripes", "Pentágono": "Pentagon",
    # ---- arranque
    "API sin puerto": "API without port", "cuadro": "frame", "atrasos": "late",
    "No se pudo abrir la API HTTP en {host}:{port}.\n\n"
    "La IP tiene que ser de esta PC y el puerto tiene que estar libre "
    "(otro programa de video en la misma PC puede estar usando el 8088).\n"
    "Cambialo en Configurar.":
        "Could not open the HTTP API on {host}:{port}.\n\n"
        "The IP has to belong to this PC and the port has to be free "
        "(another video program on the same PC may be using 8088).\n"
        "Change it in Settings.",
    # ---- errores de NDI
    "falta instalar NDI Runtime / NDI Tools (https://ndi.video)":
        "NDI Runtime / NDI Tools is not installed (https://ndi.video)",
    "la CPU no es compatible con NDI": "the CPU is not compatible with NDI",
    "no se pudo crear el emisor NDI": "could not create the NDI sender",
    "no se pudo crear el receptor NDI": "could not create the NDI receiver",
    "se perdió la conexión con la fuente NDI": "the connection to the NDI source was lost",
    # ---- página web
    "WEB": "WEB", "Página web (YouTube y cualquier sitio, con audio)": "Web page (YouTube and any site, with audio)",
    "Página web": "Web page", "Dirección de la página (por ejemplo, un video de YouTube):":
        "Page address (for example, a YouTube video):",
    "Interactuar": "Interact", "Interactuar...": "Interact...", "Interactuar - {title}": "Interact - {title}",
    "Atrás": "Back", "Adelante": "Forward", "Recargar": "Reload", "Ir": "Go",
    "Solo el video (ocupa todo el cuadro, sin el resto de la página)":
        "Video only (fills the whole frame, without the rest of the page)",
    "Lo que hacés acá le pasa a la página que sale al aire: clic, rueda y teclado funcionan como en un navegador. "
    "El botón de pantalla completa del reproductor también sirve.":
        "What you do here happens to the page on air: click, scroll wheel and keyboard work like in a browser. "
        "The player's full screen button works too.",
}

_PT = {
    "PREVIEW": "PREVIEW", "PROGRAMA": "PROGRAMA", "CORTE": "CORTE", "FUNDIDO": "FADE", "EFECTO": "EFEITO",
    "Transición del botón EFECTO; dura lo mismo que el fundido": "Transição do botão EFEITO; dura o mesmo que o fade",
    "Volumen maestro": "Volume master", "Sin entrada en preview": "Sem entrada no preview",
    "Volver al inicio": "Voltar ao início", "Repetir": "Repetir", "Editar lista": "Editar lista", "Editar capas": "Editar camadas",
    "Editar lista...": "Editar lista...", "Editar capas...": "Editar camadas...",
    "Chroma": "Chroma", "Chroma key de la entrada en preview": "Chroma key da entrada no preview",
    "＋ Agregar entrada": "＋ Adicionar entrada", "SALIDAS": "SAÍDAS", "AUDIO": "ÁUDIO", "⚙ Configurar": "⚙ Configurar",
    "Salida a pantalla completa (Esc la cierra)": "Saída em tela cheia (Esc fecha)",
    "Pantalla: apagada": "Tela: desligada", "Pantalla {n} ({w}x{h})": "Tela {n} ({w}x{h})",
    "Salida NDI® del programa.": "Saída NDI® do programa.",
    "Ver las entradas como lista (sin miniaturas, menos consumo)": "Ver as entradas como lista (sem miniaturas, menos consumo)",
    "Stinger: {name}, corte a {ms} ms": "Stinger: {name}, corte em {ms} ms",
    "Sin video: clic para elegirlo": "Sem vídeo: clique para escolher",
    "apagada": "desligada", "activo": "ativo", "iniciando": "iniciando", "detenido": "parado", "error": "erro",
    "activo, {n} cuadros perdidos": "ativo, {n} quadros perdidos",
    "Reiniciar": "Reiniciar", "Reproducir / pausa": "Reproduzir / pausar",
    "Siguiente de la lista (con su transición)": "Próximo da lista (com a sua transição)",
    "Mezclador de audio": "Mixer de áudio", "Volumen (100 = original)": "Volume (100 = original)",
    "Silenciar la entrada": "Silenciar a entrada",
    "Video": "Vídeo", "Lista de videos": "Lista de vídeos", "Imagen": "Imagem", "Título (archivo HTML)": "Título (arquivo HTML)",
    "Navegador web (URL): ticker y títulos": "Navegador web (URL): ticker e títulos", "Stream (URL)": "Stream (URL)",
    "Cámara o capturadora": "Câmera ou placa de captura", "NDI® (fuente de la red)": "NDI® (fonte da rede)",
    "Color": "Cor", "Pantalla dividida / PiP": "Tela dividida / PiP", "Set virtual": "Cenário virtual",
    "VIDEO": "VÍDEO", "LISTA": "LISTA", "IMAGEN": "IMAGEM", "COLOR": "COR", "TÍTULO": "TÍTULO",
    "COMPOSICIÓN": "COMPOSIÇÃO", "vacía": "vazia", "ERROR": "ERRO",
    "Overlay {n}: superpone esta entrada sobre el programa": "Overlay {n}: sobrepõe esta entrada ao programa",
    "Quitar la entrada": "Remover a entrada",
    "Video y audio": "Vídeo e áudio", "Imágenes": "Imagens", "Títulos HTML": "Títulos HTML",
    "Video con transparencia": "Vídeo com transparência", "Todos": "Todos",
    "Agregar video": "Adicionar vídeo", "Videos de la lista": "Vídeos da lista", "Agregar imagen": "Adicionar imagem",
    "Agregar título": "Adicionar título", "Lista": "Lista", "Título / ticker": "Título / ticker",
    "URL de la página (por ejemplo, la del ticker de TopoPro Titles):": "URL da página (por exemplo, a do ticker do TopoPro Titles):",
    "Stream de entrada": "Stream de entrada", "URL (srt://, udp://, rtmp://, http://...):": "URL (srt://, udp://, rtmp://, http://...):",
    "No se pudo agregar la entrada:\n{error}": "Não foi possível adicionar a entrada:\n{error}",
    "No se encontró ninguna cámara ni capturadora en esta PC.": "Nenhuma câmera ou placa de captura foi encontrada neste PC.",
    "Dispositivo de video:": "Dispositivo de vídeo:", "Audio:": "Áudio:", "(sin audio)": "(sem áudio)",
    "Entrada NDI®": "Entrada NDI®", "Fuente NDI (o escribí su nombre):": "Fonte NDI (ou digite o nome):",
    "Para recibir NDI hay que instalar el NDI Runtime (o NDI Tools), gratis desde":
        "Para receber NDI é preciso instalar o NDI Runtime (ou NDI Tools), grátis em",
    "Lista - {title}": "Lista - {title}", "＋ Agregar archivos": "＋ Adicionar arquivos", "Quitar": "Remover",
    "Repetir la lista": "Repetir a lista", "Paso de un video al siguiente": "Passagem de um vídeo para o próximo",
    "Corte": "Corte", "Agregar a la lista": "Adicionar à lista",
    "Duración de la transición; empieza ese tiempo antes de que termine el video":
        "Duração da transição; começa esse tempo antes do fim do vídeo",
    "Composición": "Composição", "Nombre": "Nome", "Elegir una disposición...": "Escolher um layout...",
    "Disposición": "Layout", "Capa": "Camada", "Entrada": "Entrada", "Ancho": "Largura", "Alto": "Altura",
    "Encuadre": "Enquadramento", "Capa visible": "Camada visível", "(sin entrada)": "(sem entrada)",
    "Rellenar (recorta)": "Preencher (corta)", "Entera (con bandas)": "Inteira (com faixas)",
    "Dos lados": "Lado a lado", "Dos lados con margen": "Lado a lado com margem",
    "PiP abajo a la derecha": "PiP embaixo à direita", "PiP abajo a la izquierda": "PiP embaixo à esquerda",
    "PiP arriba a la derecha": "PiP em cima à direita", "Uno grande y dos chicos": "Um grande e dois pequenos",
    "Tres columnas": "Três colunas", "Cuatro cuadros": "Quatro quadros",
    "Chroma key - {title}": "Chroma key - {title}", "Activar": "Ativar", "Color clave": "Cor chave",
    "Tolerancia": "Tolerância", "Suavizado del borde": "Suavização da borda", "Quitar reflejo": "Remover reflexo",
    "Fondo del set (imagen)": "Fundo do cenário (imagem)", "Cámara o video con fondo verde": "Câmera ou vídeo com fundo verde",
    "Frente, opcional (PNG con transparencia)": "Frente, opcional (PNG com transparência)",
    "Ubicación de la cámara": "Posição da câmera",
    "Activar el chroma key en la cámara (verde; se ajusta después con el botón Chroma)":
        "Ativar o chroma key na câmera (verde; ajuste depois com o botão Chroma)",
    "Hacen falta la imagen de fondo y una entrada para la cámara.":
        "São necessárias a imagem de fundo e uma entrada para a câmera.",
    "Fundido": "Fade", "Barrido →": "Wipe →", "Barrido ←": "Wipe ←", "Barrido ↓": "Wipe ↓", "Barrido ↑": "Wipe ↑",
    "Deslizar ←": "Deslizar ←", "Deslizar →": "Deslizar →", "Deslizar ↑": "Deslizar ↑", "Deslizar ↓": "Deslizar ↓", "Zoom": "Zoom",
    "Salidas y configuración": "Saídas e configuração", "Calidad del stream": "Qualidade do stream",
    "srt://ip:puerto   rtmp://servidor/app/clave   rtmps://...   udp://ip:puerto?pkt_size=1316":
        "srt://ip:porta   rtmp://servidor/app/chave   rtmps://...   udp://ip:porta?pkt_size=1316",
    "Destino del stream": "Destino do stream", "Bitrate de video (kbps)": "Bitrate de vídeo (kbps)",
    "Original": "Original", "Tamaño de codificación": "Tamanho de codificação", "Bitrate de audio (kbps)": "Bitrate de áudio (kbps)",
    "Codificador de video (H264)": "Codificador de vídeo (H264)", "Perfil": "Perfil", "Nivel": "Nível", "Preset": "Preset",
    "Auto": "Auto", "Recorta el programa, centrado, a la proporción elegida": "Corta o programa, centralizado, na proporção escolhida",
    "Proporción / recorte": "Proporção / corte", " segundos": " segundos", "Cuadro clave cada": "Quadro-chave a cada",
    "Hilos": "Threads", "CBR estricto": "CBR estrito", "Rellena el flujo para que el bitrate no baje del pedido":
        "Preenche o fluxo para que o bitrate não fique abaixo do pedido",
    "NAL CBR": "NAL CBR", "Señaliza el flujo como CBR (HRD); lo piden algunos servidores y enlaces SRT/UDP":
        "Sinaliza o fluxo como CBR (HRD); alguns servidores e links SRT/UDP exigem",
    "Cuadros clave alineados": "Quadros-chave alinhados",
    "Cuadros clave a intervalo fijo, sin agregar otros en los cambios de escena":
        "Quadros-chave em intervalo fixo, sem adicionar outros nas mudanças de cena",
    "opcional; si incluye -c:v, reemplaza al codificador elegido": "opcional; se incluir -c:v, substitui o codificador escolhido",
    "Parámetros FFmpeg": "Parâmetros FFmpeg", "Motor": "Motor", "Nombre NDI®": "Nome NDI®",
    "NDI® es una marca registrada de Vizrt NDI AB.": "NDI® é uma marca registrada da Vizrt NDI AB.",
    "Más información y descarga del NDI Runtime:": "Mais informações e download do NDI Runtime:",
    "Formato de video": "Formato de vídeo", "127.0.0.1:8088   (0.0.0.0:8088 = todas las placas de red)":
        "127.0.0.1:8088   (0.0.0.0:8088 = todas as placas de rede)",
    "API HTTP, IP:puerto": "API HTTP, IP:porta", "Stingers": "Stingers",
    "Video con transparencia (MOV ProRes 4444 o Animation). El corte es el momento en que\n"
    "la animación tapa la pantalla: ahí el motor cambia de entrada por debajo.\n"
    "Con \"Crear...\" armás uno con tu logo, tu texto y tus colores.":
        "Vídeo com transparência (MOV ProRes 4444 ou Animation). O corte é o momento em que\n"
        "a animação cobre a tela: aí o motor troca de entrada por baixo.\n"
        "Com \"Criar...\" você monta um com seu logo, seu texto e suas cores.",
    "Video del stinger": "Vídeo do stinger", "Crear...": "Criar...",
    "Armar este stinger con tu logo, texto y colores": "Montar este stinger com seu logo, texto e cores",
    "corte a ": "corte em ", "Stinger {n}": "Stinger {n}",
    "Esta PC no pudo abrir el codificador {name}.\nRevisá la placa de video y sus drivers, o elegí otro.":
        "Este PC não conseguiu abrir o codificador {name}.\nVerifique a placa de vídeo e seus drivers, ou escolha outro.",
    "Para aplicar el cambio hay que reiniciar el motor.\n"
    "La salida al aire se corta unos segundos y vuelve con las mismas entradas;\n"
    "el stream y la grabación hay que iniciarlos de nuevo.\n\n¿Reiniciar ahora?":
        "Para aplicar a mudança é preciso reiniciar o motor.\n"
        "A saída no ar é cortada por alguns segundos e volta com as mesmas entradas;\n"
        "o stream e a gravação precisam ser iniciados de novo.\n\nReiniciar agora?",
    "Stinger {n} con tu logo": "Stinger {n} com seu logo", "Estilo": "Estilo", "Logo de TopoPro": "Logo do TopoPro",
    "Mejor un PNG con fondo transparente": "De preferência um PNG com fundo transparente",
    "Logo": "Logo", "vacío: solo el logo": "vazio: só o logo", "en el color 3": "na cor 3",
    "Texto / destacado": "Texto / destaque", "Tomar del logo": "Pegar do logo", "Colores": "Cores",
    "Con sonido": "Com som", "Fondo del panel": "Fundo do painel", "Crear stinger": "Criar stinger",
    "No se pudo abrir el logo.": "Não foi possível abrir o logo.", "No se puede abrir el logo": "Não é possível abrir o logo",
    "No se pudo abrir el logo elegido.": "Não foi possível abrir o logo escolhido.",
    "el generador se cerró sin terminar": "o gerador fechou sem terminar",
    "No se pudo crear el stinger:\n{error}": "Não foi possível criar o stinger:\n{error}",
    "Franjas diagonales": "Faixas diagonais", "Pentágono": "Pentágono",
    "API sin puerto": "API sem porta", "cuadro": "quadro", "atrasos": "atrasos",
    "No se pudo abrir la API HTTP en {host}:{port}.\n\n"
    "La IP tiene que ser de esta PC y el puerto tiene que estar libre "
    "(otro programa de video en la misma PC puede estar usando el 8088).\n"
    "Cambialo en Configurar.":
        "Não foi possível abrir a API HTTP em {host}:{port}.\n\n"
        "O IP tem que ser deste PC e a porta tem que estar livre "
        "(outro programa de vídeo no mesmo PC pode estar usando a 8088).\n"
        "Altere em Configurar.",
    "falta instalar NDI Runtime / NDI Tools (https://ndi.video)":
        "falta instalar o NDI Runtime / NDI Tools (https://ndi.video)",
    "la CPU no es compatible con NDI": "a CPU não é compatível com NDI",
    "no se pudo crear el emisor NDI": "não foi possível criar o emissor NDI",
    "no se pudo crear el receptor NDI": "não foi possível criar o receptor NDI",
    "se perdió la conexión con la fuente NDI": "a conexão com a fonte NDI foi perdida",
    "WEB": "WEB", "Página web (YouTube y cualquier sitio, con audio)": "Página web (YouTube e qualquer site, com áudio)",
    "Página web": "Página web", "Dirección de la página (por ejemplo, un video de YouTube):":
        "Endereço da página (por exemplo, um vídeo do YouTube):",
    "Interactuar": "Interagir", "Interactuar...": "Interagir...", "Interactuar - {title}": "Interagir - {title}",
    "Atrás": "Voltar", "Adelante": "Avançar", "Recargar": "Recarregar", "Ir": "Ir",
    "Solo el video (ocupa todo el cuadro, sin el resto de la página)":
        "Só o vídeo (ocupa o quadro inteiro, sem o resto da página)",
    "Lo que hacés acá le pasa a la página que sale al aire: clic, rueda y teclado funcionan como en un navegador. "
    "El botón de pantalla completa del reproductor también sirve.":
        "O que você faz aqui acontece na página que está no ar: clique, roda e teclado funcionam como num navegador. "
        "O botão de tela cheia do player também funciona.",
}

# ---- L de publicidad
_EN.update({
    "L PUBLICIDAD": "AD L-BAR", "L": "L", "La L va {where}": "The L goes {where}",
    "Abajo a la derecha": "Bottom right", "Abajo a la izquierda": "Bottom left",
    "Arriba a la derecha": "Top right", "Arriba a la izquierda": "Top left",
    "Configurar la L: publicidad, tamaño y animación": "Set up the L: ad, size and animation",
    "Elegí primero la publicidad de la L (botón ⚙).": "Choose the L's ad first (⚙ button).",
    "No se pudo abrir la publicidad:\n{error}": "Could not open the ad:\n{error}",
    "Sin publicidad: clic para elegirla": "No ad: click to choose one",
    "{state} · {name} · video al {size} %": "{state} · {name} · video at {size} %",
    "Al aire: clic para sacarla": "On air: click to take it out", "Clic para ponerla al aire": "Click to put it on air",
    "Imagen o video": "Image or video", "PUBLI": "AD", "L de publicidad": "Ad L-bar",
    "Publicidad de la L": "Ad for the L", "Publicidad (imagen o video)": "Ad (image or video)",
    "Dónde va la L": "Where the L goes", "Tamaño del video": "Video size", "Corte": "Cut",
    "Animación de entrada y salida": "In and out animation",
    "Diseñá la publicidad a pantalla completa (por ejemplo 1920x1080): el video del\n"
    "programa tapa la esquina opuesta a la L. Un video de publicidad se repite solo.":
        "Design the ad full screen (for example 1920x1080): the program video\n"
        "covers the corner opposite the L. An ad video loops by itself.",
    "No se encontró el archivo de la publicidad.": "The ad file was not found.",
})
_PT.update({
    "L PUBLICIDAD": "L PUBLICIDADE", "L": "L", "La L va {where}": "O L fica {where}",
    "Abajo a la derecha": "Embaixo à direita", "Abajo a la izquierda": "Embaixo à esquerda",
    "Arriba a la derecha": "Em cima à direita", "Arriba a la izquierda": "Em cima à esquerda",
    "Configurar la L: publicidad, tamaño y animación": "Configurar o L: publicidade, tamanho e animação",
    "Elegí primero la publicidad de la L (botón ⚙).": "Escolha primeiro a publicidade do L (botão ⚙).",
    "No se pudo abrir la publicidad:\n{error}": "Não foi possível abrir a publicidade:\n{error}",
    "Sin publicidad: clic para elegirla": "Sem publicidade: clique para escolher",
    "{state} · {name} · video al {size} %": "{state} · {name} · vídeo a {size} %",
    "Al aire: clic para sacarla": "No ar: clique para tirar", "Clic para ponerla al aire": "Clique para colocar no ar",
    "Imagen o video": "Imagem ou vídeo", "PUBLI": "PUBLI", "L de publicidad": "L de publicidade",
    "Publicidad de la L": "Publicidade do L", "Publicidad (imagen o video)": "Publicidade (imagem ou vídeo)",
    "Dónde va la L": "Onde fica o L", "Tamaño del video": "Tamanho do vídeo",
    "Animación de entrada y salida": "Animação de entrada e saída",
    "Diseñá la publicidad a pantalla completa (por ejemplo 1920x1080): el video del\n"
    "programa tapa la esquina opuesta a la L. Un video de publicidad se repite solo.":
        "Crie a publicidade em tela cheia (por exemplo 1920x1080): o vídeo do\n"
        "programa cobre o canto oposto ao L. Um vídeo de publicidade se repete sozinho.",
    "No se encontró el archivo de la publicidad.": "O arquivo da publicidade não foi encontrado.",
})

# ---- opciones de entrada, disparadores, transiciones 1-4, streams extra, captura, shows y API
_EN.update({
    "Opciones de la entrada - {title}": "Input options - {title}",
    "Reproducir al salir al aire (programa u overlay)": "Play when it goes on air (program or overlay)",
    "Pausar al dejar el aire": "Pause when it leaves the air",
    "Empezar desde el principio cada vez que sale al aire": "Start from the beginning every time it goes on air",
    "Retardo de la imagen": "Video delay", "Retardo del audio": "Audio delay", "Sin retardo": "No delay",
    "Para emparejar una cámara o un NDI cuyo audio y video llegan desfasados: se atrasa\nlo que llega antes.":
        "To match a camera or NDI source whose audio and video arrive out of sync: delay\nwhatever arrives first.",
    "Ganancia del audio": "Audio gain", "Centro": "Center", "centro": "center", "Balance": "Balance",
    "I": "L", "D": "R", "izq.": "left", "der.": "right",
    "Audio siempre al aire (suena aunque la entrada no esté en programa)":
        "Audio always on air (heard even when the input is not in program)",
    "Disparadores: cuando pasa algo con esta entrada, el motor ejecuta una función de la API":
        "Triggers: when something happens with this input, the engine runs an API function",
    "＋ Agregar disparador": "＋ Add trigger", "(esta misma entrada)": "(this same input)",
    "(ninguna: preview / programa)": "(none: preview / program)", "opcional": "optional",
    "Cuando": "When", "Función": "Function", "Valor": "Value", "Segundos": "Seconds",
    "Al terminar": "On completion", "Al entrar al programa": "On transition in",
    "Al salir del programa": "On transition out", "Al entrar como overlay": "On overlay in",
    "Al salir del overlay": "On overlay out", "Cuando faltan N segundos": "When N seconds remain",
    "Al terminar la cuenta regresiva": "On countdown completed",
    "Clave del stream": "Stream key", "opcional: se agrega al final de la URL": "optional: added at the end of the URL",
    "Destinos adicionales: salen a la vez con el botón STREAM, con la misma calidad.":
        "Additional destinations: they go out together with the STREAM button, at the same quality.",
    "Stream {n} (URL y clave)": "Stream {n} (URL and key)", "vacío = no se usa": "empty = not used",
    "Stream": "Stream",
    "Transiciones": "Transitions", "Transición {n}": "Transition {n}",
    "Los botones 1 a 4 del centro (y Transition1..4 de la API).": "Buttons 1 to 4 in the center (and Transition1..4 in the API).",
    "Transición {n}: {what} (se cambia en Configurar)": "Transition {n}: {what} (change it in Settings)",
    "FUNDE": "FADE", "BARRE": "WIPE", "DESLIZA": "SLIDE", "ZOOM": "ZOOM",
    "Quién puede usar la API": "Who can use the API",
    "local = esta PC y la red local   * = cualquiera   o IPs: 192.168.1.20, 10.0.0.0/24":
        "local = this PC and the local network   * = anyone   or IPs: 192.168.1.20, 10.0.0.0/24",
    "Quién puede manejar el motor por la API. Esta PC siempre puede.":
        "Who can control the engine through the API. This PC always can.",
    "Contraseña de la API": "API password", "vacía = sin contraseña": "empty = no password",
    "Con contraseña, cada llamada tiene que traer &Password=... (o usuario y clave del\n"
    "navegador). El Playout y las demás herramientas tienen que tenerla configurada.":
        "With a password, every call must include &Password=... (or the browser's user and\n"
        "password). Playout and the other tools must have it configured.",
    "No se entiende la lista de quién puede usar la API.\n"
    "Usá local, * o IPs y redes separadas por comas (192.168.1.20, 10.0.0.0/24).":
        "The list of who can use the API is not valid.\n"
        "Use local, * or IPs and networks separated by commas (192.168.1.20, 10.0.0.0/24).",
    "Silenciar el audio del programa (todas las salidas)": "Mute the program audio (all outputs)",
    "Opciones": "Options",
    "Opciones de la entrada en preview: al aire, retardos y disparadores":
        "Options of the input in preview: on air, delays and triggers",
    "Opciones de la entrada (al aire, retardos, disparadores)...": "Input options (on air, delays, triggers)...",
    "Captura de esta entrada (PNG)": "Snapshot of this input (PNG)",
    "📷 Captura": "📷 Snapshot", "📷 Guardada": "📷 Saved",
    "Guarda el programa en PNG (Imágenes\\TopoPro Engine)": "Saves the program as PNG (Pictures\\TopoPro Engine)",
    "Shows": "Shows", "Show": "Show",
    "Guardar o abrir un show: todas las entradas, transiciones, stingers y la L":
        "Save or open a show: all inputs, transitions, stingers and the L",
    "Guardar show...": "Save show...", "Abrir show...": "Open show...", "Abrir el último show": "Open the last show",
    "Guardar show": "Save show", "Abrir show": "Open show",
    "No se encontró el show {path}.": "Show {path} was not found.",
    "Abrir el show reemplaza todas las entradas, también la que está al aire.\n¿Seguir?":
        "Opening the show replaces all inputs, including the one on air.\nContinue?",
})
_PT.update({
    "Opciones de la entrada - {title}": "Opções da entrada - {title}",
    "Reproducir al salir al aire (programa u overlay)": "Reproduzir ao entrar no ar (programa ou overlay)",
    "Pausar al dejar el aire": "Pausar ao sair do ar",
    "Empezar desde el principio cada vez que sale al aire": "Começar do início toda vez que entrar no ar",
    "Retardo de la imagen": "Atraso da imagem", "Retardo del audio": "Atraso do áudio", "Sin retardo": "Sem atraso",
    "Para emparejar una cámara o un NDI cuyo audio y video llegan desfasados: se atrasa\nlo que llega antes.":
        "Para alinear uma câmera ou NDI cujo áudio e vídeo chegam defasados: atrasa-se\no que chega antes.",
    "Ganancia del audio": "Ganho do áudio", "Centro": "Centro", "centro": "centro", "Balance": "Balanço",
    "I": "E", "D": "D", "izq.": "esq.", "der.": "dir.",
    "Audio siempre al aire (suena aunque la entrada no esté en programa)":
        "Áudio sempre no ar (soa mesmo que a entrada não esteja no programa)",
    "Disparadores: cuando pasa algo con esta entrada, el motor ejecuta una función de la API":
        "Gatilhos: quando algo acontece com esta entrada, o motor executa uma função da API",
    "＋ Agregar disparador": "＋ Adicionar gatilho", "(esta misma entrada)": "(esta mesma entrada)",
    "(ninguna: preview / programa)": "(nenhuma: preview / programa)", "opcional": "opcional",
    "Cuando": "Quando", "Función": "Função", "Valor": "Valor", "Segundos": "Segundos",
    "Al terminar": "Ao terminar", "Al entrar al programa": "Ao entrar no programa",
    "Al salir del programa": "Ao sair do programa", "Al entrar como overlay": "Ao entrar como overlay",
    "Al salir del overlay": "Ao sair do overlay", "Cuando faltan N segundos": "Quando faltarem N segundos",
    "Al terminar la cuenta regresiva": "Ao terminar a contagem regressiva",
    "Clave del stream": "Chave do stream", "opcional: se agrega al final de la URL": "opcional: vai no final da URL",
    "Destinos adicionales: salen a la vez con el botón STREAM, con la misma calidad.":
        "Destinos adicionais: saem junto com o botão STREAM, com a mesma qualidade.",
    "Stream {n} (URL y clave)": "Stream {n} (URL e chave)", "vacío = no se usa": "vazio = não é usado",
    "Stream": "Stream",
    "Transiciones": "Transições", "Transición {n}": "Transição {n}",
    "Los botones 1 a 4 del centro (y Transition1..4 de la API).": "Os botões 1 a 4 do centro (e Transition1..4 da API).",
    "Transición {n}: {what} (se cambia en Configurar)": "Transição {n}: {what} (muda-se em Configurar)",
    "FUNDE": "FUNDE", "BARRE": "WIPE", "DESLIZA": "DESLIZA", "ZOOM": "ZOOM",
    "Quién puede usar la API": "Quem pode usar a API",
    "local = esta PC y la red local   * = cualquiera   o IPs: 192.168.1.20, 10.0.0.0/24":
        "local = este PC e a rede local   * = qualquer um   ou IPs: 192.168.1.20, 10.0.0.0/24",
    "Quién puede manejar el motor por la API. Esta PC siempre puede.":
        "Quem pode controlar o motor pela API. Este PC sempre pode.",
    "Contraseña de la API": "Senha da API", "vacía = sin contraseña": "vazia = sem senha",
    "Con contraseña, cada llamada tiene que traer &Password=... (o usuario y clave del\n"
    "navegador). El Playout y las demás herramientas tienen que tenerla configurada.":
        "Com senha, cada chamada precisa trazer &Password=... (ou usuário e senha do\n"
        "navegador). O Playout e as demais ferramentas precisam tê-la configurada.",
    "No se entiende la lista de quién puede usar la API.\n"
    "Usá local, * o IPs y redes separadas por comas (192.168.1.20, 10.0.0.0/24).":
        "A lista de quem pode usar a API não é válida.\n"
        "Use local, * ou IPs e redes separadas por vírgulas (192.168.1.20, 10.0.0.0/24).",
    "Silenciar el audio del programa (todas las salidas)": "Silenciar o áudio do programa (todas as saídas)",
    "Opciones": "Opções",
    "Opciones de la entrada en preview: al aire, retardos y disparadores":
        "Opções da entrada em preview: no ar, atrasos e gatilhos",
    "Opciones de la entrada (al aire, retardos, disparadores)...": "Opções da entrada (no ar, atrasos, gatilhos)...",
    "Captura de esta entrada (PNG)": "Captura desta entrada (PNG)",
    "📷 Captura": "📷 Captura", "📷 Guardada": "📷 Salva",
    "Guarda el programa en PNG (Imágenes\\TopoPro Engine)": "Salva o programa em PNG (Imagens\\TopoPro Engine)",
    "Shows": "Shows", "Show": "Show",
    "Guardar o abrir un show: todas las entradas, transiciones, stingers y la L":
        "Salvar ou abrir um show: todas as entradas, transições, stingers e o L",
    "Guardar show...": "Salvar show...", "Abrir show...": "Abrir show...", "Abrir el último show": "Abrir o último show",
    "Guardar show": "Salvar show", "Abrir show": "Abrir show",
    "No se encontró el show {path}.": "O show {path} não foi encontrado.",
    "Abrir el show reemplaza todas las entradas, también la que está al aire.\n¿Seguir?":
        "Abrir o show substitui todas as entradas, inclusive a que está no ar.\nContinuar?",
})
# Buses de audio (grupo 4)
_EN.update({
    "(entrada dinámica {n})": "(dynamic input {n})",
    "Datos": "Data", "Fuentes de datos": "Data sources",
    "Fuentes de datos: una planilla CSV o Excel que llena los títulos fila por fila":
        "Data sources: a CSV or Excel sheet that fills the titles row by row",
    "＋ Agregar planilla...": "＋ Add sheet...", "Nombre (el que usa la API)": "Name (the one the API uses)",
    "Archivo": "File", "Hoja": "Sheet", "Fila": "Row", "de {n}": "of {n}", " s": " s", "No": "No",
    "▶ Avanzar solo": "▶ Auto advance", "Avance automático cada": "Auto advance every", "Fila actual": "Current row",
    "Columna": "Column", "Vínculos: qué columna va a qué campo (id del elemento) de qué título":
        "Links: which column goes to which field (element id) of which title",
    "Título": "Title", "Campo": "Field", "＋ Agregar vínculo": "＋ Add link", "Quitar vínculo": "Remove link",
    "Cerrar": "Close", "id del elemento": "element id", "Planilla": "Sheet", "Planillas": "Sheets",
    "No se pudo abrir la planilla: {error}": "Could not open the sheet: {error}",
    "Ya hay una fuente con ese nombre.": "There is already a source with that name.",
    "no se encontró el archivo": "file not found",
    "Puerto de la API TCP": "TCP API port", "Apagada": "Off", "TCP sin puerto": "TCP without port",
    "0 = apagada. La de vMix (SUBSCRIBE TALLY, ACTS, XML, FUNCTION); usa la misma IP que la API HTTP.":
        "0 = off. The vMix one (SUBSCRIBE TALLY, ACTS, XML, FUNCTION); uses the same IP as the HTTP API.",
    "Velocidad del clip (fuera de 100 % va sin sonido)": "Clip speed (muted when not 100 %)",
    "Marcado en {time} (clic derecho: borrar)": "Marked at {time} (right click: clear)",
    "Marcar acá (la posición actual)": "Mark here (the current position)",
    "el punto de entrada está después del final": "the in point is after the end",
    "el punto de salida tiene que estar después del de entrada": "the out point must be after the in point",
    "Color": "Colour", "Corrección de color y recorte de la entrada en preview":
        "Colour correction and crop of the input in preview",
    "Color y recorte - {title}": "Colour and crop - {title}", "Tono (grados)": "Hue (degrees)",
    "Saturación": "Saturation", "Ganancia (brillo)": "Gain (brightness)", "Gamma (medios tonos)": "Gamma (midtones)",
    "Lift (negros)": "Lift (blacks)", "Recorte: {side}": "Crop: {side}", "Izquierda": "Left", "Arriba": "Top",
    "Derecha": "Right", "Abajo": "Bottom", "Volver a lo original": "Back to original",
    "Volumen del bus {name}": "Bus {name} volume", "Silenciar el bus {name}": "Mute bus {name}",
    "El bus {name} también suena en el master": "Bus {name} is also sent to the master",
    "Buses de audio": "Audio buses", "Audio": "Audio", "Grabación": "Recording", "Monitor de audio": "Audio monitor",
    "Master es el audio del programa. Los buses A a G son mezclas aparte: en Configurar → Audio\n"
    "cada salida (stream, grabación, NDI, monitor) elige si sale con el master o con un bus.":
        "Master is the program audio. Buses A to G are separate mixes: in Settings → Audio\n"
        "each output (stream, recording, NDI, monitor) chooses the master or a bus.",
    "De dónde sale el audio de cada salida: el master (el programa) o un bus A a G.\n"
    "Qué entradas van a cada bus se elige en Opciones de cada entrada.":
        "Where each output takes its audio from: the master (the program) or a bus A to G.\n"
        "Which inputs go to each bus is chosen in each input's Options.",
})
_PT.update({
    "(entrada dinámica {n})": "(entrada dinâmica {n})",
    "Datos": "Dados", "Fuentes de datos": "Fontes de dados",
    "Fuentes de datos: una planilla CSV o Excel que llena los títulos fila por fila":
        "Fontes de dados: uma planilha CSV ou Excel que preenche os títulos linha por linha",
    "＋ Agregar planilla...": "＋ Adicionar planilha...", "Nombre (el que usa la API)": "Nome (o que a API usa)",
    "Archivo": "Arquivo", "Hoja": "Folha", "Fila": "Linha", "de {n}": "de {n}", " s": " s", "No": "Não",
    "▶ Avanzar solo": "▶ Avançar sozinho", "Avance automático cada": "Avanço automático a cada",
    "Fila actual": "Linha atual", "Columna": "Coluna",
    "Vínculos: qué columna va a qué campo (id del elemento) de qué título":
        "Vínculos: qual coluna vai para qual campo (id do elemento) de qual título",
    "Título": "Título", "Campo": "Campo", "＋ Agregar vínculo": "＋ Adicionar vínculo", "Quitar vínculo": "Remover vínculo",
    "Cerrar": "Fechar", "id del elemento": "id do elemento", "Planilla": "Planilha", "Planillas": "Planilhas",
    "No se pudo abrir la planilla: {error}": "Não foi possível abrir a planilha: {error}",
    "Ya hay una fuente con ese nombre.": "Já existe uma fonte com esse nome.",
    "no se encontró el archivo": "arquivo não encontrado",
    "Puerto de la API TCP": "Porta da API TCP", "Apagada": "Desligada", "TCP sin puerto": "TCP sem porta",
    "0 = apagada. La de vMix (SUBSCRIBE TALLY, ACTS, XML, FUNCTION); usa la misma IP que la API HTTP.":
        "0 = desligada. A do vMix (SUBSCRIBE TALLY, ACTS, XML, FUNCTION); usa o mesmo IP da API HTTP.",
    "Velocidad del clip (fuera de 100 % va sin sonido)": "Velocidade do clipe (fora de 100 % fica sem som)",
    "Marcado en {time} (clic derecho: borrar)": "Marcado em {time} (clique direito: apagar)",
    "Marcar acá (la posición actual)": "Marcar aqui (a posição atual)",
    "el punto de entrada está después del final": "o ponto de entrada está depois do final",
    "el punto de salida tiene que estar después del de entrada": "o ponto de saída tem que estar depois do de entrada",
    "Color": "Cor", "Corrección de color y recorte de la entrada en preview":
        "Correção de cor e recorte da entrada em preview",
    "Color y recorte - {title}": "Cor e recorte - {title}", "Tono (grados)": "Matiz (graus)",
    "Saturación": "Saturação", "Ganancia (brillo)": "Ganho (brilho)", "Gamma (medios tonos)": "Gama (meios-tons)",
    "Lift (negros)": "Lift (pretos)", "Recorte: {side}": "Recorte: {side}", "Izquierda": "Esquerda", "Arriba": "Em cima",
    "Derecha": "Direita", "Abajo": "Embaixo", "Volver a lo original": "Voltar ao original",
    "Volumen del bus {name}": "Volume do bus {name}", "Silenciar el bus {name}": "Silenciar o bus {name}",
    "El bus {name} también suena en el master": "O bus {name} também vai para o master",
    "Buses de audio": "Buses de áudio", "Audio": "Áudio", "Grabación": "Gravação", "Monitor de audio": "Monitor de áudio",
    "Master es el audio del programa. Los buses A a G son mezclas aparte: en Configurar → Audio\n"
    "cada salida (stream, grabación, NDI, monitor) elige si sale con el master o con un bus.":
        "Master é o áudio do programa. Os buses A a G são mixagens à parte: em Configurar → Áudio\n"
        "cada saída (stream, gravação, NDI, monitor) escolhe se sai com o master ou com um bus.",
    "De dónde sale el audio de cada salida: el master (el programa) o un bus A a G.\n"
    "Qué entradas van a cada bus se elige en Opciones de cada entrada.":
        "De onde sai o áudio de cada saída: o master (o programa) ou um bus A a G.\n"
        "Quais entradas vão para cada bus se escolhe nas Opções de cada entrada.",
})

LANGUAGE = current_language()
tr = make_translator({"es": {}, "en": _EN, "pt": _PT})

_DROPPED = re.compile(r"activo, (\d+) cuadros perdidos")


def status_text(status):
    """Estado de una salida ("activo", "error: ...") en el idioma de la interfaz."""
    if status is None:
        return tr("apagada")
    if status.startswith("error: "):
        return f"{tr('error')}: {tr(status[len('error: '):])}"
    match = _DROPPED.fullmatch(status)
    return tr("activo, {n} cuadros perdidos", n=match.group(1)) if match else tr(status)

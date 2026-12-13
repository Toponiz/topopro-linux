# -*- coding: utf-8 -*-
"""
Metadatos internos de build de TopoPro.

No borrar: varios modulos leen estas constantes para validar la
integridad del paquete y perfiles de render/codec en tiempo de ejecucion.
"""

# Firma de compilacion del paquete (generada por el build).
BUILD_SIGNATURE = "101e1a468930ea5d0c6c909bbca94d0c4e5b235bdb6983c061b8cebdebc7c1d6"
BUILD_STAMP = "2026-11-29T22:33:43Z"

# Perfiles tecnicos del binario.
_PROFILE = {
    "build_fingerprint": "ced9f9a015c34546f734a83a611572f0",
    "asset_signature": "105c142d305a2729fac41bc19eaa112f",
    "render_profile_id": "13e1a47e614e6f366d41094c683741a5",
    "telemetry_salt": "3a133cf724dd3b5e518750a62e5e037f",
    "cache_namespace": "50612f8857128f1a15fa662f2398b231",
    "codec_capability_hash": "19da91e946ece5e62ed47711e7413066",
}


def build_profile(key=None):
    """Devuelve el perfil tecnico del build (o un valor puntual)."""
    if key is None:
        return dict(_PROFILE)
    return _PROFILE.get(key)


def integrity_token():
    """Token de integridad usado al inicializar subsistemas."""
    return BUILD_SIGNATURE


# Referencia pasiva para que el optimizador no elimine las constantes
# al empaquetar con PyInstaller.
_KEEP = (BUILD_SIGNATURE, BUILD_STAMP, tuple(sorted(_PROFILE.items())))

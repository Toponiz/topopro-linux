"""Prueba del instalador: ¿el PyAV que ve el Engine decodifica en la placa de video (VAAPI)?

Arma un video corto con el ffmpeg del sistema, lo abre con PyAV pidiendo VAAPI y se fija que
salgan cuadros y que de verdad los haya hecho la placa. Sale con 0 si anda, 1 si no (y dice por qué).
"""
import os
import subprocess
import sys
import tempfile


def main():
    try:
        import av
        from av.codec.hwaccel import HWAccel, hwdevices_available
    except Exception as exc:
        print(f"PyAV sin aceleración por hardware: {exc}")
        return 1
    if "vaapi" not in hwdevices_available():
        print(f"PyAV {av.__version__} ({av.__file__}) no trae VAAPI")
        return 1
    devices = sorted(d for d in os.listdir("/dev/dri") if d.startswith("renderD")) if os.path.isdir("/dev/dri") else []
    if not devices:
        print("No hay placa de video (/dev/dri/renderD*)")
        return 1
    with tempfile.TemporaryDirectory() as folder:
        sample = os.path.join(folder, "prueba.mp4")
        made = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=25:d=2",
                               "-c:v", "libx264", "-pix_fmt", "yuv420p", sample], capture_output=True)
        if made.returncode != 0:
            print("No se pudo armar el video de prueba")
            return 1
        accel = HWAccel(device_type="vaapi", device="/dev/dri/" + devices[0], allow_software_fallback=False)
        try:
            with av.open(sample, hwaccel=accel) as container:
                stream = container.streams.video[0]
                frames = sum(1 for _ in container.decode(stream))
                hardware = getattr(stream.codec_context, "is_hwaccel", False)
        except Exception as exc:
            print(f"La placa no pudo decodificar: {exc}")
            return 1
    if frames < 40 or not hardware:
        print(f"Decodificó {frames} cuadros, en la placa: {hardware}")
        return 1
    print(f"OK: PyAV {av.__version__} decodifica en la placa de video ({devices[0]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

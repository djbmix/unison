"""Prueba rápida del motor: python tests/test_scanner.py"""
import os, shutil, struct, sys, tempfile, wave, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from unison.scanner import Scanner, apply_rule

def tone(path, secs, freq=440, rate=8000):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(12000*math.sin(2*math.pi*freq*i/rate))) for i in range(int(rate*secs))))

def main():
    tmp = tempfile.mkdtemp()
    try:
        a, b, c = (os.path.join(tmp, d) for d in ("A", "B", "C"))
        for d in (a, b, c): os.makedirs(d)
        tone(os.path.join(a, "Song One.wav"), 3, 440)
        shutil.copy(os.path.join(a, "Song One.wav"), os.path.join(b, "Song One.wav"))      # duplicado exacto
        shutil.copy(os.path.join(a, "Song One.wav"), os.path.join(c, "Otro nombre.wav"))   # mismo contenido, otro nombre
        tone(os.path.join(a, "Song Two.wav"), 3, 550)
        tone(os.path.join(b, "Song Two.wav"), 3, 880)                                      # mismo nombre/tamaño/duración, distinto contenido
        tone(os.path.join(a, "01 - Artist - Hello.wav"), 3.0, 300)
        tone(os.path.join(b, "Artist - Hello.wav"), 3.5, 300)                              # similar
        open(os.path.join(a, "._Song One.wav"), "wb").write(b"x")                          # basura de macOS

        g = Scanner([tmp], "exact", confirm_hash=True).run()
        print("exact+hash:", [[os.path.relpath(f.path, tmp) for f in x.files] for x in g]); assert len(g) == 1
        g = Scanner([tmp], "exact", confirm_hash=False).run()
        print("exact sin hash:", len(g)); assert len(g) == 2
        g = Scanner([tmp], "hash").run()
        print("hash:", [[os.path.relpath(f.path, tmp) for f in x.files] for x in g]); assert len(g) == 1 and len(g[0].files) == 3
        g = Scanner([tmp], "similar", tolerance=2.0).run()
        print("similar tol 2:", [x.label for x in g]); assert len(g) >= 1
        g2 = Scanner([tmp], "similar", tolerance=0.1).run()
        assert len(g2) < len(g) or all(len(x.files) >= 2 for x in g2)
        apply_rule(g[0], "recommended"); assert sum(f.keep for f in g[0].files) == 1
        print("OK")
    finally:
        shutil.rmtree(tmp)
main()

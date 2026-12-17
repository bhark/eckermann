{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  POINTER_LIBS = pkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc.lib pkgs.zlib pkgs.glib ];
  OMP_THREAD_LIMIT = "1";
  TESSDATA_PREFIX = "${pkgs.tesseract}/share/tessdata";
  packages = with pkgs; [
    bubblewrap xvfb-run xauth xdotool xclip openbox
    libreoffice firefox mousepad pcmanfm geany dbus espeak-ng sox tesseract
    (python3.withPackages (p: [ p.pillow p.python-xlib p.odfpy p.psutil p.tkinter p.tesserocr p.numpy p.onnxruntime p.tokenizers ]))
  ];
}

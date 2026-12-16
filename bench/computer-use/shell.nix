{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  POINTER_LIBS = pkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc.lib pkgs.zlib pkgs.glib ];
  packages = with pkgs; [
    bubblewrap xvfb-run xauth xdotool xclip openbox
    libreoffice firefox mousepad pcmanfm dbus espeak-ng sox
    (python3.withPackages (p: [ p.pillow p.python-xlib p.odfpy p.psutil p.tkinter ]))
  ];
}

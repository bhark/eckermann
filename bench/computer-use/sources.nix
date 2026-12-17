{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  packages = with pkgs; [
    ffmpeg
    (python3.withPackages (p: [ p.pillow p.pyarrow ]))
  ];
}

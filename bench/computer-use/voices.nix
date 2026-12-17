{ pkgs ? import <nixpkgs> {} }:
(pkgs.callPackage ./shell.nix { inherit pkgs; }).overrideAttrs (old: {
  nativeBuildInputs = old.nativeBuildInputs ++ [ pkgs.piper-tts ];
})

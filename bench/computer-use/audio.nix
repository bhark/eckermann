{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  packages = with pkgs; [
    cargo rustc pkg-config cmake clang rustPlatform.bindgenHook webkitgtk_4_1 gtk-layer-shell
    libayatana-appindicator alsa-lib pulseaudio vulkan-headers vulkan-loader shaderc
  ];
}

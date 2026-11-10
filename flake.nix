{
  description = "Sachin's macOS development environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    darwin.url = "github:LnL7/nix-darwin/master";
  };

  outputs = { self, nixpkgs, darwin }:
    let
      system = "aarch64-darwin";
      pkgs = import nixpkgs {
        inherit system;
        overlays = [];
      };
    in
    {
      darwinConfigurations."MacBook-Air.local" = darwin.lib.darwinSystem {
        modules = [ ./configuration.nix ];
      };
    };
}
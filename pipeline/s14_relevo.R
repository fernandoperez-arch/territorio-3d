# Etapa 14 — relevo sombreado com rayshader (Tyler Morgan-Wall, GPL-3). Chamado por s14_relevo.py; não rodar direto.
# Entradas em <dir>: dem_<nome>.csv.gz (alturas, linha 1 = norte), agua_<nome>.png, linhas_<nome>.png, params_<nome>.json-like (.txt)
args <- commandArgs(trailingOnly = TRUE); dir <- args[1]; nome <- args[2]; passo <- args[3]
lib <- Sys.getenv("R_LIBS_USER"); if (nzchar(lib)) .libPaths(c(lib, .libPaths()))
options(rgl.useNULL = TRUE); suppressPackageStartupMessages(library(rayshader))
p <- as.list(read.csv(file.path(dir, paste0("params_", nome, ".csv")), stringsAsFactors = FALSE))
z <- as.matrix(read.csv(gzfile(file.path(dir, paste0("dem_", nome, ".csv.gz"))), header = FALSE)); dimnames(z) <- NULL
m <- t(z)                                              # rayshader: linhas = oeste→leste, colunas = norte→sul
zs <- p$celula_m / p$exagero                           # zscale = metros por pixel ÷ exagero vertical
agua <- png::readPNG(file.path(dir, paste0("agua_", nome, ".png")))
oclusao <- function(m, zs, k = 3) {                      # oclusão é suave: calcula em 1/k da resolução e reamplia (9× menos contas)
  i <- seq(1, nrow(m), k); j <- seq(1, ncol(m), k); o <- ambient_shade(m[i, j], zscale = zs * k, multicore = FALSE)
  o[pmin(length(j), (seq_len(ncol(m)) - 1) %/% k + 1), pmin(length(i), (seq_len(nrow(m)) - 1) %/% k + 1)][seq_len(ncol(m)), seq_len(nrow(m))]
}
sol <- function(a) add_shadow(add_shadow(a, ray_shade(m, zscale = zs, sunaltitude = p$sol_altura, sunangle = p$sol_azimute, multicore = FALSE), 0.45), oclusao(m, zs), 0.25)
base <- sphere_shade(m, texture = p$paleta, zscale = zs, sunangle = p$sol_azimute)
if (passo == "mapa") {
  png::writePNG(sol(add_overlay(base, agua, alphalayer = 0.85)), file.path(dir, paste0("mapa_", nome, ".png")))
} else {
  linhas <- png::readPNG(file.path(dir, paste0("linhas_", nome, ".png")))
  tex <- sol(add_overlay(add_overlay(base, agua, alphalayer = 0.9), linhas, alphalayer = 1))
  plot_3d(tex, m, zscale = zs, fov = 0, theta = p$theta, phi = 38, zoom = 0.62, windowsize = c(1600, 1000), solid = TRUE, soliddepth = "auto", solidcolor = "#6b5b4b", shadow = TRUE, background = "white")
  render_highquality(file.path(dir, paste0("cena_", nome, ".png")), samples = 96, width = 1600, height = 1000, lightdirection = p$sol_azimute, lightaltitude = p$sol_altura, lightintensity = 650, interactive = FALSE, parallel = TRUE)
}
cat("rayshader", as.character(packageVersion("rayshader")), "| matriz", dim(m)[1], "x", dim(m)[2], "| ok\n")

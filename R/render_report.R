# Render from any working directory: Rscript --vanilla R/render_report.R
args <- grep("^--file=", commandArgs(FALSE), value=TRUE)
source_files <- Filter(function(x) is.character(x) && length(x)==1L,
                       lapply(sys.frames(), function(x) x$ofile))
script <- if (length(source_files)) {
  tail(source_files, 1L)[[1L]]
} else if (length(args)) {
  # Rscript encodes spaces in --file as ~+~ on some R installations.
  gsub("~\\+~", " ", sub("^--file=", "", args[1]))
} else "R/render_report.R"
report_dir <- dirname(normalizePath(script, mustWork=TRUE))
for (package in c("rmarkdown", "knitr")) {
  if (!requireNamespace(package, quietly=TRUE)) stop("Install the R package: ", package)
}
# RStudio ships Pandoc; use it if it is not already on the system PATH.
if (!rmarkdown::pandoc_available()) {
  candidates <- c(
    "/Applications/RStudio.app/Contents/Resources/app/quarto/bin/tools/aarch64",
    "/Applications/RStudio.app/Contents/Resources/app/quarto/bin/tools/x86_64",
    "/Applications/RStudio.app/Contents/MacOS/pandoc"
  )
  candidates <- candidates[file.exists(file.path(candidates, "pandoc"))]
  if (length(candidates)) Sys.setenv(RSTUDIO_PANDOC=candidates[1])
}
if (!rmarkdown::pandoc_available()) stop("Pandoc is required. Install RStudio or set RSTUDIO_PANDOC.")
rmarkdown::render(file.path(report_dir, "report.Rmd"), output_file="report.html",
                  envir=new.env(parent=globalenv()), quiet=TRUE)
message("Created: ", file.path(report_dir, "report.html"))

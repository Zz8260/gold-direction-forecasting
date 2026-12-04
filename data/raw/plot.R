#' # Market trends
#'
#' Plot each group of market series over its available date range using the stored CSV labels.
#' Use the original dates and available observations.
#' Run from the project root with `Rscript --vanilla data/raw/plot.R`.
#' The output directory contains a Markdown overview, its R Markdown source, and five PNG figures.
#' This script uses knitr spin syntax. The `#'` comments are prose and `#+` starts a code chunk.

#+ setup, include=FALSE
for (p in c("ggplot2", "knitr")) if (!requireNamespace(p, quietly=TRUE)) stop("Missing package: ", p)
library(ggplot2)
in_report <- function() isTRUE(getOption("knitr.in.progress"))
knitr::opts_chunk$set(echo=FALSE, message=FALSE, warning=TRUE)
source_paths <- Filter(function(x) is.character(x) && length(x)==1L,
                       lapply(sys.frames(), function(x) x$ofile))
script_arg <- grep("^--file=", commandArgs(FALSE), value=TRUE)
script_path <- if (length(source_paths)) tail(source_paths, 1L)[[1L]] else if (length(script_arg)) sub("^--file=", "", script_arg[1L]) else NULL
candidate_dirs <- c(if (!is.null(script_path)) dirname(script_path), getwd())
candidate_dirs <- candidate_dirs[dir.exists(candidate_dirs)]
project_root <- normalizePath(candidate_dirs[1L], mustWork=TRUE)
repeat {
  if (dir.exists(file.path(project_root,"data","raw")) && dir.exists(file.path(project_root,"outputs"))) break
  parent <- dirname(project_root)
  if (parent==project_root) stop("Could not locate the project root.")
  project_root <- parent
}
output_dir <- file.path(project_root,"outputs","charts")
chart_dir <- output_dir
dir.create(chart_dir, recursive=TRUE, showWarnings=FALSE)

read_series <- function(key, column, label, unit, positive=TRUE) {
  source <- read.csv(file.path(project_root,"data","raw",paste0(key,"_raw.csv")),
                     stringsAsFactors=FALSE, na.strings=c("", ".", "NA"))
  date_column <- intersect(c("day","observation_date"), names(source))
  column <- intersect(column, names(source))
  if (!length(date_column) || !length(column)) stop(key," is missing a date or value column.")
  column <- column[1L]
  dates <- as.Date(source[[date_column[1L]]], format="%Y-%m-%d")
  values <- suppressWarnings(as.numeric(source[[column]]))
  if (anyNA(dates) || anyDuplicated(dates) || any(!is.na(source[[column]]) & is.na(values)) ||
      any(!is.na(values) & !is.finite(values)) || (positive && any(values<=0,na.rm=TRUE))) stop(key," failed data validation.")
  data <- data.frame(Date=dates,Value=values,Series=label)
  data <- data[order(data$Date),]
  valid <- data[!is.na(data$Value),]
  if (nrow(valid)<2L) stop(key," has too few valid observations.")
  list(data=data, summary=data.frame(Indicator=label,Unit=unit,Start=min(valid$Date),
       End=max(valid$Date),Valid=nrow(valid),Missing=sum(is.na(values))))
}
series <- list(
  gold=read_series("gold","avg_price","Gold","USD / troy oz"),
  hsi=read_series("hsi","HSI","Hang Seng","Index points"),
  csi300=read_series("csi300","CSI300","CSI 300","Index points"),
  nikkei225=read_series("nikkei225","NIKKEI225","Nikkei 225","Index points"),
  stoxx600=read_series("stoxx600","STOXX600","STOXX Europe 600","Index points"),
  nasdaq100=read_series("nasdaq100","NASDAQ100","Nasdaq-100","Index points"),
  sp500=read_series("sp500","SP500","S&P 500","Index points"),
  vix=read_series("vix",c("VIX","VIXCLS"),"VIX","Volatility index points"),
  dxy=read_series("dxy","DXY","DXY","Index points"),
  dgs2=read_series("dgs2","DGS2","2-year Treasury","% per annum",FALSE),
  dgs10=read_series("dgs10","DGS10","10-year Treasury","% per annum",FALSE)
)
coverage <- do.call(rbind,lapply(series,function(x) x$summary))
plot_theme <- theme_minimal(base_size=12,base_family="sans") + theme(
  plot.background=element_rect(fill="#FAF9F6",color=NA),panel.grid.minor=element_blank(),
  panel.grid.major.x=element_blank(),panel.grid.major.y=element_line(color="#E4E1D9",linewidth=0.3),
  plot.title=element_text(size=21,face="bold",color="#252A30"),
  plot.subtitle=element_text(color="#626970",margin=margin(b=12)),
  axis.text=element_text(color="#535B63"),axis.title.y=element_text(margin=margin(r=12)),
  legend.position="top",legend.justification="left",legend.key.width=grid::unit(1.1,"cm"),
  plot.caption=element_text(color="#626970",hjust=0,margin=margin(t=12)),
  plot.margin=margin(20,22,16,16))
make_plot <- function(data,title,subtitle,y_label,colors,caption,percent=FALSE) {
  observed <- do.call(rbind,lapply(split(data,data$Series),function(x) {
    x <- x[!is.na(x$Value),];x <- x[order(x$Date),]
    x$Segment <- paste(x$Series,cumsum(c(TRUE,as.numeric(diff(x$Date))>7L)))
    x
  }))
  period <- range(observed$Date)
  subtitle <- sprintf("%s | %s to %s", subtitle, period[1L], period[2L])
  labels <- if (percent) function(x) paste0(format(x,trim=TRUE),"%") else scales::label_number()
  ggplot(observed,aes(Date,Value,color=Series)) + geom_line(aes(group=Segment),linewidth=0.65) +
    scale_color_manual(values=colors) +
    scale_x_date(date_breaks="1 year",date_labels="%Y",expand=expansion(mult=c(0.015,0.025))) +
    scale_y_continuous(labels=labels,expand=expansion(mult=c(0.06,0.08))) +
    labs(title=title,subtitle=subtitle,x=NULL,y=y_label,color=NULL,caption=caption) + plot_theme
}
show_plot <- function(plot,filename) {
  if (in_report()) {
    ggsave(file.path(chart_dir,filename),plot=plot,width=11.5,height=6.7,units="in",dpi=250,bg="#FAF9F6")
    cat(sprintf("![](%s)\n\n",filename))
  } else if (interactive()) print(plot)
  invisible(plot)
}

#' ## 1. Global equity index trends
#'
#' Set each index to **100** on the first date with a close for all six markets.
#' Each series shows relative changes in its local-currency price index.
#' Markets with the same date label can close at different times.

#+ equities, results='asis'
equity_keys <- c("nasdaq100","sp500","hsi","csi300","nikkei225","stoxx600")
equity_tables <- lapply(equity_keys,function(key) {
  table <- series[[key]]$data
  table <- table[!is.na(table$Value),c("Date","Value")]
  names(table)[2L] <- key
  table
})
common_equities <- Reduce(function(x,y) merge(x,y,by="Date"),equity_tables)
if (!nrow(common_equities)) stop("The equity indices have no common date with valid closes.")
equity_base_date <- min(common_equities$Date)
equity_data <- do.call(rbind,lapply(equity_keys,function(key) {
  table <- series[[key]]$data
  base <- table$Value[table$Date==equity_base_date]
  table <- table[table$Date>=equity_base_date,]
  table$Value <- 100*table$Value/base
  table
}))
equity_colors <- c("Nasdaq-100"="#287A8E","S&P 500"="#66559A","Hang Seng"="#D27D40",
                   "CSI 300"="#42885C","Nikkei 225"="#B34E68","STOXX Europe 600"="#807535")
equity_data$Series <- factor(equity_data$Series,levels=names(equity_colors))
equities_plot <- make_plot(equity_data,"Global equity indices",
  sprintf("Daily closing levels | %s = 100",equity_base_date),"Rebased index level",equity_colors,
  "Sources: FRED, Yahoo Finance, Eastmoney and Tencent Finance.\nCSV date labels; missing values are not filled.") +
  geom_hline(yintercept=100,linetype="dashed",color="#ADB3B8",linewidth=0.35) +
  guides(color=guide_legend(nrow=2,byrow=TRUE))
show_plot(equities_plot,"01_equity_indices.png")

#' ## 2. US Treasury yields
#'
#' Both maturities share an axis in annual percent.
#' A value of **4.25%** represents the annualized market yield.

#+ treasuries, results='asis'
treasury_data <- rbind(series$dgs2$data,series$dgs10$data)
treasury_plot <- make_plot(treasury_data,"US Treasury yields",
  "Daily constant-maturity market yields | 2-year and 10-year","Yield (% per annum)",
  c("2-year Treasury"="#287A8E","10-year Treasury"="#B34E42"),
  "Source: Federal Reserve Board H.15, via FRED. Missing observations are not filled.",percent=TRUE)
show_plot(treasury_plot,"02_treasury_yields.png")

#' ## 3. Daily average gold price
#'
#' Gold is the provider's UTC daily average in USD per troy ounce.

#+ gold, results='asis'
gold_plot <- make_plot(series$gold$data,"Daily average gold price","Provider daily average | UTC dates",
  "USD per troy ounce",c("Gold"="#A67818"),"Source: Gold API. Daily average prices.") + theme(legend.position="none")
show_plot(gold_plot,"03_gold_price.png")

#' ## 4. US Dollar Index (DXY)
#'
#' DXY is shown in daily closing index points.

#+ dollar, results='asis'
dxy_plot <- make_plot(series$dxy$data,"US Dollar Index (DXY)","Daily closing index level | DX-Y.NYB",
  "Index points",c("DXY"="#66559A"),"Source: Yahoo Finance. Date labels from the current CSV.") + theme(legend.position="none")
show_plot(dxy_plot,"04_dollar_index.png")

#' ## 5. Cboe Volatility Index (VIX)
#'
#' VIX is shown separately in volatility index points.

#+ volatility, results='asis'
vix_plot <- make_plot(series$vix$data,"Cboe Volatility Index (VIX)","Daily closing volatility index level",
  "VIX index points",c("VIX"="#B34E42"),"Source: Cboe, via FRED. Missing observations are not filled.") + theme(legend.position="none")
show_plot(vix_plot,"05_vix.png")

#' ## Data coverage
#'
#' Missing counts come from the source CSVs and can reflect dates introduced by an outer join.
#' The table shows the full source coverage, while the equity chart starts on the common base date.
#' The charts connect available observations and break the line at gaps longer than seven days.

#+ coverage, results='asis'
if (in_report()) cat(knitr::kable(coverage,format="pipe",row.names=FALSE),sep="\n")

#+ render, include=FALSE
if (!in_report()) {
  # Use knitr to generate Markdown with a reusable R Markdown source.
  report_script <- file.path(project_root,"data","raw","plot.R")
  rmd_path <- file.path(output_dir,"market_trends.Rmd")
  md_path <- file.path(output_dir,"market_trends.md")
  writeLines(knitr::spin(text=readLines(report_script,warn=FALSE,encoding="UTF-8"),knit=FALSE),rmd_path,useBytes=TRUE)
  local({
    previous_wd <- getwd(); on.exit(setwd(previous_wd),add=TRUE); setwd(output_dir)
    knitr::knit(input=rmd_path,output=md_path,envir=new.env(parent=globalenv()),quiet=TRUE)
  })
  message("Markdown report: ",md_path)
  message("R Markdown source: ",rmd_path)
  message("Five charts: ",chart_dir)
}

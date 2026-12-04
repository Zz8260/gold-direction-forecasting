#' # 市场走势分类图表
#'
#' 读取当前 data/raw 中的数据，按 CSV 日期标签分组展示完整有效时间范围。
#' 图表不再次调整日期，原始数据不改写、不填补。
#' 运行：Rscript --vanilla data/raw/plot.R。
#' 输出：outputs/charts/market_trends.md、market_trends.Rmd 及五张 PNG 图片。
#' 本文件以 knitr spin 语法编写：这些文字注释是 Markdown，#+ 标记代码块。

#+ setup, include=FALSE
for (p in c("ggplot2", "knitr")) if (!requireNamespace(p, quietly=TRUE)) stop("缺少包：", p)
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
  if (parent==project_root) stop("无法定位项目根目录。")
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
  if (!length(date_column) || !length(column)) stop(key," 缺少日期或数值列。")
  column <- column[1L]
  dates <- as.Date(source[[date_column[1L]]], format="%Y-%m-%d")
  values <- suppressWarnings(as.numeric(source[[column]]))
  if (anyNA(dates) || anyDuplicated(dates) || any(!is.na(source[[column]]) & is.na(values)) ||
      any(!is.na(values) & !is.finite(values)) || (positive && any(values<=0,na.rm=TRUE))) stop(key," 数据校验失败。")
  data <- data.frame(Date=dates,Value=values,Series=label)
  data <- data[order(data$Date),]
  valid <- data[!is.na(data$Value),]
  if (nrow(valid)<2L) stop(key," 有效数据不足。")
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

#' ## 1. 股票指数：统一基准比较走势
#'
#' 六个股票指数在首个共同有效交易日设为 **100**，比较相对变化。
#' 这里只统一基准，没有换汇，也不代表包含分红再投资的总回报。
#' 各市场同日标签不等于信息同时可得。

#+ equities, results='asis'
equity_keys <- c("nasdaq100","sp500","hsi","csi300","nikkei225","stoxx600")
equity_tables <- lapply(equity_keys,function(key) {
  table <- series[[key]]$data
  table <- table[!is.na(table$Value),c("Date","Value")]
  names(table)[2L] <- key
  table
})
common_equities <- Reduce(function(x,y) merge(x,y,by="Date"),equity_tables)
if (!nrow(common_equities)) stop("股票指数没有共同有效基准日。")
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

#' ## 2. 美国国债收益率：DGS2 与 DGS10
#'
#' 两个期限使用同一百分比纵轴，不进行基准化。
#' 例如 **4.25%** 是年化收益率，不是债券价格或投资回报。

#+ treasuries, results='asis'
treasury_data <- rbind(series$dgs2$data,series$dgs10$data)
treasury_plot <- make_plot(treasury_data,"US Treasury yields",
  "Daily constant-maturity market yields | 2-year and 10-year","Yield (% per annum)",
  c("2-year Treasury"="#287A8E","10-year Treasury"="#B34E42"),
  "Source: Federal Reserve Board H.15, via FRED. Missing observations are not filled.",percent=TRUE)
show_plot(treasury_plot,"02_treasury_yields.png")

#' ## 3. 黄金日均价格
#'
#' 单位为美元／金衡盎司。黄金为 UTC 日均价，并非每日收盘价。

#+ gold, results='asis'
gold_plot <- make_plot(series$gold$data,"Daily average gold price","Provider daily average | UTC dates",
  "USD per troy ounce",c("Gold"="#A67818"),"Source: Gold API. Daily average prices.") + theme(legend.position="none")
show_plot(gold_plot,"03_gold_price.png")

#' ## 4. 美元指数 DXY
#'
#' 单独展示美元指数每日收盘点位，不与不同单位的其他类别混用同一纵轴。

#+ dollar, results='asis'
dxy_plot <- make_plot(series$dxy$data,"US Dollar Index (DXY)","Daily closing index level | DX-Y.NYB",
  "Index points",c("DXY"="#66559A"),"Source: Yahoo Finance. Date labels from the current CSV.") + theme(legend.position="none")
show_plot(dxy_plot,"04_dollar_index.png")

#' ## 5. 市场波动指标 VIX
#'
#' VIX 表示预期波动程度，单独展示其收盘点位，不当作股票价格或累计收益。

#+ volatility, results='asis'
vix_plot <- make_plot(series$vix$data,"Cboe Volatility Index (VIX)","Daily closing volatility index level",
  "VIX index points",c("VIX"="#B34E42"),"Source: Cboe, via FRED. Missing observations are not filled.") + theme(legend.position="none")
show_plot(vix_plot,"05_vix.png")

#' ## 数据覆盖与缺失值
#'
#' 下表根据当前 CSV 计算。Missing 是源表缺失行数，可能来自跨市场日历外连接，
#' 不可直接解释为漏报交易日。股票图从共同基准日开始，表中显示完整源覆盖。
#' 所有图仅连接实际有效观测；超过 7 天的数据间隔断开连线。

#+ coverage, results='asis'
if (in_report()) cat(knitr::kable(coverage,format="pipe",row.names=FALSE),sep="\n")

#+ render, include=FALSE
if (!in_report()) {
  # knitr 直接生成 Markdown，不依赖 Pandoc；同时保留可 Knit 的 Rmd。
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

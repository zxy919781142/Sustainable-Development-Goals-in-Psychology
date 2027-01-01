# Retrieve incoming citation records using the OpenCitations Index v1 API.
# Rscript code/processing/1.4_citations.R [articles_meta.csv] [output_directory] [batch_size]
# Required: DOI column. Optional OPEN_CITATIONS_TOKEN (authorization header),
# OPEN_CITATIONS_BASE_URL (compatible v1 endpoint ending in /citations).
# Output and checkpoints are local, article-level data; do not commit them.

library(readr)
library(httr2)
library(dplyr)

args <- commandArgs(trailingOnly = TRUE)
input <- if (length(args) >= 1L) args[[1]] else "data/articles_meta.csv"
out <- if (length(args) >= 2L) args[[2]] else "results/processing/citations"
batch_size <- if (length(args) >= 3L) as.integer(args[[3]]) else 1000L
if (is.na(batch_size) || batch_size < 1L) stop("Batch size must be a positive integer.")
if (!file.exists(input)) stop("Provide the locally held article metadata CSV.")
articles <- read_csv(input, col_types = cols(.default = col_character()), show_col_types = FALSE)
if (!"DOI" %in% names(articles)) stop("Article metadata must include DOI.")
normalize_doi <- function(x) {
  x <- trimws(x)
  x <- sub("^https?://(dx\\.)?doi\\.org/|^doi:[[:space:]]*", "", x, ignore.case = TRUE)
  tolower(x)
}
all_dois <- normalize_doi(articles$DOI)
dois <- unique(all_dois[!is.na(all_dois) & nzchar(all_dois)])
if (!length(dois)) stop("No nonempty DOIs to query.")

api <- sub("/+$", "", Sys.getenv("OPEN_CITATIONS_BASE_URL",
                                  "https://api.opencitations.net/index/v1/citations"))
token <- Sys.getenv("OPEN_CITATIONS_TOKEN")
dir.create(out, recursive = TRUE, showWarnings = FALSE)
checkpoints <- file.path(out, "checkpoints")
dir.create(checkpoints, showWarnings = FALSE)
manifest <- file.path(checkpoints, "manifest.rds")
settings <- list(dois = dois, api = api, batch_size = batch_size, version = 1L)
atomic_save <- function(obj, path) {
  tmp <- paste0(path, ".tmp")
  saveRDS(obj, tmp)
  if (!file.rename(tmp, path)) stop("Could not save checkpoint.")
}
if (file.exists(manifest)) {
  if (!identical(readRDS(manifest), settings)) stop("Input or settings changed; use a new output directory.")
} else {
  atomic_save(settings, manifest)
}

empty <- function() data.frame(cited = character(), citing = character(), date = character(),
                                source = character())
clean_value <- function(x) {
  if (is.null(x) || length(x) != 1L || is.na(x)) return(NA_character_)
  as.character(x)
}
# The v1 response can include source prefixes and multiple index values.
# Select COCI when explicitly present; non-COCI-only records are not included.
# When the response is unprefixed, retain it but mark its index as unverified.
extract_value <- function(x) {
  x <- clean_value(x)
  if (is.na(x)) return(list(value = NA_character_, source = "unverified"))
  if (!grepl("=>", x, fixed = TRUE)) return(list(value = trimws(x), source = "unverified"))
  pieces <- trimws(strsplit(x, ";", fixed = TRUE)[[1]])
  coci <- pieces[grepl("^coci[[:space:]]*=>", pieces, ignore.case = TRUE)]
  if (!length(coci)) return(list(value = NA_character_, source = "other_index"))
  list(value = trimws(sub("^.*?=>", "", coci[1], perl = TRUE)), source = "coci")
}
retrieve <- function(doi) {
  if (!grepl("^10\\.[0-9]+/.+", doi)) return(list(status = "invalid_doi", rows = empty()))
  tryCatch({
    encoded <- paste(vapply(strsplit(doi, "/", fixed = TRUE)[[1]],
                            utils::URLencode, character(1), reserved = TRUE), collapse = "/")
    url <- paste0(api, "/", encoded)
    req <- request(url) |> req_headers(Accept = "application/json") |>
      req_timeout(90) |> req_retry(max_tries = 3) |>
      req_throttle(rate = 120 / 60)
    if (nzchar(token)) req <- req_headers(req, authorization = token)
    response <- resp_body_json(req_perform(req))
    if (!is.list(response) || !is.null(names(response))) stop("Unexpected API response.")
    if (!length(response)) return(list(status = "empty_response", rows = empty()))
    rows <- lapply(response, function(record) {
      if (!is.list(record) || !"citing" %in% names(record)) stop("Unexpected citation record.")
      citing <- extract_value(record$citing)
      oci <- extract_value(record$oci)
      if (citing$source == "other_index" ||
          (citing$source == "unverified" && oci$source == "other_index")) return(NULL)
      if (citing$source == "unverified" && oci$source == "coci") citing$source <- "coci"
      if (is.na(citing$value) || !nzchar(citing$value)) stop("Invalid citing DOI.")
      creation <- extract_value(record$creation)
      data.frame(cited = doi, citing = normalize_doi(citing$value),
                 date = creation$value, source = citing$source)
    })
    rows <- bind_rows(empty(), bind_rows(rows)) |> distinct(cited, citing, .keep_all = TRUE)
    list(status = if (nrow(rows)) "records_returned" else "no_coci_records", rows = rows)
  }, error = function(e) list(status = "request_failed", rows = empty()))
}

# Save only after the whole batch has been processed, including its last DOI.
# Resume successful requests and retry previously failed ones.
batches <- split(dois, ceiling(seq_along(dois) / batch_size))
for (i in seq_along(batches)) {
  path <- file.path(checkpoints, sprintf("batch_%06d.rds", i))
  batch <- batches[[i]]
  saved <- if (file.exists(path)) readRDS(path) else list()
  for (doi in batch) {
    if (is.null(saved[[doi]]) || identical(saved[[doi]]$status, "request_failed")) {
      saved[[doi]] <- retrieve(doi)
    }
  }
  atomic_save(saved, path)
  message("Processed batch ", i, " / ", length(batches))
}
all_results <- do.call(c, lapply(seq_along(batches), function(i) {
  readRDS(file.path(checkpoints, sprintf("batch_%06d.rds", i)))
}))
status <- data.frame(DOI = dois, status = vapply(all_results[dois], function(x) x$status, character(1)),
                     n_records = vapply(all_results[dois], function(x) {
                       if (x$status != "records_returned") return(NA_integer_)
                       nrow(x$rows)
                     }, integer(1)))
# A successful empty result is not proof of zero citations or database coverage.
# Preserve the paper's treatment of no returned records as missing citation data.
citations <- bind_rows(empty(), bind_rows(lapply(all_results, function(x) x$rows)))
write_csv(citations, file.path(out, "citations.csv"))
write_csv(status, file.path(out, "citation_status.csv"))
message("DOIs with returned records: ", sum(status$status == "records_returned"))
message("Failed requests: ", sum(status$status == "request_failed"))

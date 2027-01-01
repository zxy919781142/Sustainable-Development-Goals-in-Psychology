# Map journal titles to APA subject categories using a local reference snapshot.
# Rscript code/processing/1.3_journals.R [articles_meta.csv] [apa_journal_categories.csv] [output.csv]
# If the snapshot is missing, attempt to obtain it from the public APA directory.
# Optional: journal_other_title (semicolon-separated aliases) in the article input.
# Optional LLM fallback requires JOURNAL_LLM_BASE_URL and JOURNAL_LLM_MODEL.
# Only journal titles and candidate categories are sent to the configured endpoint.

library(readr)
library(stringr)
library(rvest)
library(httr2)

args <- commandArgs(trailingOnly = TRUE)
input <- if (length(args) >= 1L) args[[1]] else "data/articles_meta.csv"
lookup_path <- if (length(args) >= 2L) args[[2]] else "data/apa_journal_categories.csv"
output <- if (length(args) >= 3L) args[[3]] else "results/processing/journals.csv"

read_chars <- function(path) read_csv(path, col_types = cols(.default = col_character()),
                                     show_col_types = FALSE)
normal_title <- function(x) str_to_lower(str_squish(str_replace_all(x, "&amp;", "&")))
fetch_apa <- function() {
  url <- "https://www.apa.org/pubs/journals/browse?query=subject&type=journal"
  page <- read_html(url)
  links <- html_attr(html_elements(page, xpath = "//section[@class='sbluebg']//a"), "href")
  links <- unique(links[!is.na(links) & grepl("query=subject:", links, fixed = TRUE)])
  if (!length(links)) stop("APA directory layout changed; provide a saved category snapshot.")
  rows <- lapply(links, function(link) {
    category <- sub(".*query=subject:", "", link)
    category <- utils::URLdecode(gsub("+", " ", sub("&.*$", "", category), fixed = TRUE))
    target <- xml2::url_absolute(link, url)
    target <- paste0(target, "&pageSize=50")
    journals <- html_text2(html_elements(read_html(target), xpath = "//ol//p[@class='title']"))
    if (!length(journals)) stop("Could not read all APA category pages; use a saved snapshot.")
    # Do not silently truncate categories with potentially more than one page.
    if (length(journals) >= 50L) stop("Possible APA pagination; provide a complete saved snapshot.")
    data.frame(journal = journals, category = category)
  })
  unique(do.call(rbind, rows))
}
if (!file.exists(input)) stop("Provide the locally held article metadata CSV.")
articles <- read_chars(input)
if (!"journal" %in% names(articles)) stop("Article metadata must include journal.")
if (!"journal_other_title" %in% names(articles)) articles$journal_other_title <- NA_character_

if (file.exists(lookup_path)) {
  reference <- read_chars(lookup_path)
} else {
  reference <- fetch_apa()
  dir.create(dirname(lookup_path), recursive = TRUE, showWarnings = FALSE)
  write_csv(reference, lookup_path)
}
if (!all(c("journal", "category") %in% names(reference))) {
  stop("APA lookup must contain journal and category.")
}
reference <- reference[!is.na(reference$journal) & !is.na(reference$category) &
                         nzchar(trimws(reference$journal)) & nzchar(trimws(reference$category)), ]
if (!nrow(reference)) stop("Category lookup is empty.")
reference$key <- normal_title(reference$journal)
categories <- unique(reference$category)
journals <- unique(articles$journal[!is.na(articles$journal) & nzchar(trimws(articles$journal))])

# Existing optional fallback is opt-in. It sends only the journal title, not
# publication metadata. Use an approved endpoint and record its model revision.
base <- Sys.getenv("JOURNAL_LLM_BASE_URL")
model <- Sys.getenv("JOURNAL_LLM_MODEL")
token <- Sys.getenv("JOURNAL_LLM_API_KEY")
classify <- function(journal) {
  if (!nzchar(base) || !nzchar(model)) return(NA_character_)
  prompt <- paste0("Consider the academic journal '", journal,
                   "'. Which one of the following categories fits best?\nCategories: ",
                   paste(categories, collapse = "; "), "\nReturn only one category exactly.")
  tryCatch({
    req <- request(paste0(sub("/+$", "", base), "/chat/completions")) |>
      req_body_json(list(model = model, messages = list(list(role = "user", content = prompt)))) |>
      req_timeout(90) |> req_retry(max_tries = 3)
    if (nzchar(token)) req <- req_auth_bearer_token(req, token)
    parsed <- resp_body_json(req_perform(req))
    answer <- trimws(parsed$choices[[1]]$message$content)
    if (length(answer) != 1L || !answer %in% categories) return(NA_character_)
    answer
  }, error = function(e) NA_character_)
}

get_category <- function(journal) {
  direct <- unique(reference$category[reference$key == normal_title(journal)])
  if (length(direct)) {
    # Preserve the original first-match behaviour for multiple APA listings,
    # using the order in the saved reference and reporting the ambiguity.
    return(c(direct[1], if (length(direct) > 1L) "direct_multiple" else "direct"))
  }
  aliases <- unique(unlist(str_split(articles$journal_other_title[which(articles$journal == journal)], ";")))
  aliases <- aliases[!is.na(aliases) & nzchar(trimws(aliases))]
  candidate <- unique(reference$category[reference$key %in% normal_title(aliases)])
  if (length(candidate) == 1L) return(c(candidate, "alias"))
  if (length(candidate) > 1L) return(c(NA_character_, "ambiguous_alias"))
  fallback <- classify(journal)
  c(fallback, if (is.na(fallback)) "unmatched" else "llm")
}
mapped <- t(vapply(journals, get_category, character(2)))
result <- data.frame(journal = journals, category = mapped[, 1], match_method = mapped[, 2])
dir.create(dirname(output), recursive = TRUE, showWarnings = FALSE)
write_csv(result, output)
message("Mapped ", sum(!is.na(result$category)), " of ", nrow(result), " journals.")

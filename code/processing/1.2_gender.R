# Infer article-level gender indicators from a locally held first-name lookup.
# Rscript code/processing/1.2_gender.R [author_names.csv] [genderize.csv] [output.csv]
# Required author inputs: id, author_first_names (semicolon-separated, in author order).
# Required lookup: first_name, gender (original Genderize header "Gender" also accepted).
# Do not publish the source names, lookup file, or article-level output.

library(readr)
library(stringr)

args <- commandArgs(trailingOnly = TRUE)
input <- if (length(args) >= 1L) args[[1]] else "data/private/author_names.csv"
lookup_path <- if (length(args) >= 2L) args[[2]] else "data/private/genderize.csv"
output <- if (length(args) >= 3L) args[[3]] else "results/processing/gender.csv"

read_chars <- function(path) {
  if (!file.exists(path)) stop("Required private input is missing: ", basename(path))
  read_csv(path, col_types = cols(.default = col_character()), show_col_types = FALSE)
}

articles <- read_chars(input)
lookup <- read_chars(lookup_path)
if (!all(c("id", "author_first_names") %in% names(articles))) {
  stop("Author input must contain id and author_first_names.")
}
if (anyNA(articles$id) || any(!nzchar(trimws(articles$id))) || anyDuplicated(articles$id)) {
  stop("Article IDs must be unique and nonempty.")
}
if ("Gender" %in% names(lookup) && !"gender" %in% names(lookup)) {
  names(lookup)[names(lookup) == "Gender"] <- "gender"
}
if (!all(c("first_name", "gender") %in% names(lookup))) {
  stop("Genderize lookup must contain first_name and gender (or Gender).")
}
lookup$first_name <- str_squish(lookup$first_name)
lookup$gender <- tolower(trimws(lookup$gender))
lookup$gender[!lookup$gender %in% c("female", "male")] <- NA_character_
lookup <- unique(lookup[, c("first_name", "gender")])
lookup <- lookup[!is.na(lookup$first_name) & nzchar(lookup$first_name), ]
if (anyDuplicated(lookup$first_name)) {
  stop("Conflicting lookup rows: resolve duplicate name entries before classification.")
}

# Preserve the original first-name extraction and Genderize-only indicators.
# No new probability threshold is imposed. Unclassified names remain unknown.
parse_names <- function(x) {
  if (is.na(x) || !nzchar(trimws(x))) return(character(0))
  x <- str_replace_all(x, "\\b[A-Z][:punct:]", "")
  x <- str_replace_all(x, "\\b[a-z][:punct:]", "")
  str_squish(str_extract(str_split(x, ";")[[1]], "[A-Z][:alpha:]+"))
}

gender_vector <- setNames(lookup$gender, lookup$first_name)
indicators <- function(x) {
  names <- parse_names(x)
  if (!length(names)) return(c(NA_real_, NA_real_, NA_real_, NA_real_))
  labels <- unname(gender_vector[names])
  female <- labels == "female"
  # The original implementation uses mean() without na.rm: unknown authors
  # make the whole team proportion missing, not zero.
  c(as.numeric(female[1]), as.numeric(female[length(female)]),
    mean(female), length(female))
}
values <- t(vapply(articles$author_first_names, indicators, numeric(4)))
result <- data.frame(id = articles$id, female_first = as.logical(values[, 1]),
                     female_last = as.logical(values[, 2]),
                     female_percent = values[, 3], n_authors = as.integer(values[, 4]))
dir.create(dirname(output), recursive = TRUE, showWarnings = FALSE)
write_csv(result, output)
message("Processed ", nrow(result), " articles; no first names were exported.")

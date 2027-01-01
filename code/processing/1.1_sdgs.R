# SDG detection using text2sdg. Run from the repository root:
# Rscript code/processing/1.1_sdgs.R data/articles_meta.csv results/processing/sdgs.csv 1000 2

library(readr)
library(dplyr)
library(text2sdg)
library(parallel)

args <- commandArgs(trailingOnly = TRUE)
input <- if (length(args) >= 1) args[[1]] else "data/articles_meta.csv"
output <- if (length(args) >= 2) args[[2]] else "results/processing/sdgs.csv"
batch_size <- if (length(args) >= 3) as.integer(args[[3]]) else 1000L
workers <- if (length(args) >= 4) as.integer(args[[4]]) else 2L
stopifnot(!is.na(batch_size), batch_size > 0, !is.na(workers), workers > 0)

if (!file.exists(input)) stop("Provide the locally held article or validation metadata CSV.")
# Read only the fields needed by the package; never export the input text.
articles <- read_csv(input, col_types = cols(.default = col_character()),
                     col_select = all_of(c("id", "title", "abstract")),
                     show_col_types = FALSE)
stopifnot(all(c("id", "title", "abstract") %in% names(articles)),
          !anyNA(articles$id), all(nzchar(trimws(articles$id))),
          !anyDuplicated(articles$id))
eligible <- articles %>%
  filter(!is.na(title), !is.na(abstract),
         nzchar(trimws(title)), nzchar(trimws(abstract))) %>%
  mutate(text = paste0(title, ". ", abstract))

dir.create(dirname(output), recursive = TRUE, showWarnings = FALSE)
batches <- split(seq_len(nrow(eligible)),
                 ceiling(seq_len(nrow(eligible)) / batch_size))

run_batch <- function(indices, eligible) {
  subset <- eligible[indices, , drop = FALSE]
  hits <- text2sdg::detect_sdg(subset$text)
  if (nrow(hits) == 0L) {
    return(tibble::tibble(id = character(), sdg = character()))
  }
  doc <- as.integer(as.character(hits$document))
  if (anyNA(doc) || any(doc < 1L | doc > nrow(subset))) {
    stop("Unexpected text2sdg document index")
  }
  hits %>% mutate(id = subset$id[doc], sdg = as.character(sdg))
}

run_all <- function() {
  if (!length(batches)) return(tibble::tibble(id = character(), sdg = character()))
  if (workers == 1L) return(bind_rows(lapply(batches, run_batch, eligible = eligible)))
  cl <- makeCluster(min(workers, length(batches)), type = "PSOCK")
  on.exit(stopCluster(cl), add = TRUE)
  clusterEvalQ(cl, library(dplyr))
  bind_rows(parLapply(cl, batches, run_batch, eligible = eligible))
}

message("text2sdg version: ", as.character(packageVersion("text2sdg")))
hits <- run_all()
write_csv(hits, output)
# Separate article-level coverage: no hit is a negative only if text was eligible.
coverage <- tibble::tibble(id = articles$id,
                           status = ifelse(articles$id %in% eligible$id, "ok", "missing_text"),
                           has_sdg = ifelse(articles$id %in% eligible$id,
                                            articles$id %in% hits$id, NA))
write_csv(coverage, sub("(\\.csv)?$", "_coverage.csv", output))

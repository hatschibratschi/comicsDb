g = list(
  dir = list(
    bibl = '~/Library/Mobile Documents/iCloud~md~obsidian/Documents/projekte/Bibliothek'
  )
)
g$file = list(
  comixList = file.path(g$dir, 'comixList.md')
)

convertItDate = function(x){
  months = data.frame(
      english_months = c("January", "February", "March", "April", "May", "June", 
                      "July", "August", "September", "October", "November", "December")
    , italian_months = c("Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", 
                        "Luglio", "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre")
  )
  for (i in 1:nrow(months)) {
    x <- gsub(months$italian_months[i], months$english_months[i], x)
  }
  dmy(paste("01", x))
}

# get text after all list items
getListItems = function(x){
  r = x[startsWith(x, '- ')]
  r = gsub(pattern = '- ', replacement = '', x = r)
  r
}

writeMd = function(x, file){
  print(paste('write to ', file))
  writeLines(parsermd::as_document(x), file)
}

getIntestazioneList = function(x, serie = NULL, title, url, collection) {
  serie = serie
  series = x[2]
  # Get volume - value after the last '#' in the string
  vol = sub(".*#\\s*", "", series)
  # Remove everything after the last '#' from series
  series = trimws(sub("#[^#]*$", "", series))
  editor = x[6]
  date = convertItDate(x[8])
  list(
      serie = serie
    , series = series
    , collection = collection
    , title = title
    , vol = vol
    , date = date
    , editor = editor
    , url = url
  )
}

getPersonList = function(x){
  d = data.table(
    name = x[seq(from = 1, to = length(x), by = 2)]
    , type = x[seq(from = 2, to = length(x), by = 2)]
    )
  # format typ - remove bad characters
  d[, type := gsub(".*\\(([^)]+)\\).*", "\\1", type)]
  # to avoid same type-names, add the number to each multiple type
  d[, `:=` (c = seq_len(.N), n = .N), by = .(type)]
  # add number to each multiple type greater than 1
  d[n > 1 & c > 1, type := paste(type, c)]
  # as.list(d[,.(type, name)])
  setNames(d$name, d$type)
}

# get text in html element by xPath
getTextByXPath = function(html, xPath){
  htmlElement = html |> html_elements(xpath = xPath)
  text <- htmlElement |>
    html_nodes(xpath = ".//text()") |>  # Get all text nodes within the selected element
    html_text(trim = TRUE)                # Extract text and trim whitespace
  text
}

getIsCollection = function(html, serie){
  # check for collection
  collectionRaw = getTextByXPath(html = html, xPath = '//*[@id="maintext_albo"]')
  collectionN = length(collectionRaw[collectionRaw == serie]) - 1
  isCollection = ifelse(collectionN > 1, TRUE, FALSE)
  # if(isCollection) print(paste('collection with', collectionN, 'elements found'))
  isCollection
}

# get html source, check for collections and extract infos for each markdown file from html
getInfosForUrl = function(url){

  # url = urlsToDo[4]
  print(paste(Sys.time(), 'read from url', url))
  html = read_html(url)
  
  intestazione = getTextByXPath(html = html, xPath = '//*[@id="intestazione"]')
  
  alboita_dettagli = getTextByXPath(html = html, xPath = '//*[@id="maintext_albo"]/div[1]/div[1]')
  # sinossi = getTextByXPath(html = html, xPath = '//*[@id="maintext_albo"]/div[1]/div[2]')
  
  if(length(alboita_dettagli) == 0){
    alboita_dettagli = getTextByXPath(html = html, xPath = '//*[@id="maintext_albo"]/div[2]/div[1]')
    personList = alboita_dettagli[4:length(alboita_dettagli)]
  }

  serie = alboita_dettagli[1]
  title = alboita_dettagli[2]

  isCollection = getIsCollection(html, serie)
  if(isCollection){
    # for a collection create a list of infos for each book in the collection (on list item) infos[[n]]
    collection = substr(intestazione[3], 3, str_length(intestazione[3]))
    print(paste('collection name is:', collection))

    # search for serie-name 3 elements ahead
    index = 1
    i = 1
    infos = list(NULL)
    while(i < 4){
      alboita_dettagli = getTextByXPath(html = html, xPath = glue('//*[@id="maintext_albo"]/div[{index}]/div[1]'))
      if(length(alboita_dettagli) > 0 && alboita_dettagli[1] == serie){
        title = alboita_dettagli[2]
        personList = getPersonList(alboita_dettagli[4:length(alboita_dettagli)])
      
        info = getIntestazioneList(intestazione, serie, title, url, collection)
        info = c(info, personList)
        infos[[length(infos) + 1]] = info

        # print(paste('data found at', index))
        i = 1
      } else {
        # print(paste('no data found at', index))
        i = i + 1
      }
      index = index + 1
    }
    infos = infos[2:length(infos)] # remove first NULL element :-/

  } else {
    # create a list with infos for one book infos[[1]]
    collection = ''
    personList = getPersonList(alboita_dettagli[4:length(alboita_dettagli)])
    
    infos = getIntestazioneList(intestazione, serie, title, url, collection)
    infos = list(c(infos, personList))
  }
  infos
}

writeInfoToMd = function(info){
  dirSerie = file.path(g$dir$bibl, info$serie)
  if(!dir.exists(dirSerie)) dir.create(dirSerie)
    
    ast = rmd_ast(list(
      rmd_yaml(info)
  ))
  
  file = file.path(dirSerie, paste0(info$title, '_', info$vol, '.md'))
  print(paste(Sys.time(), 'write vol', info$vol, 'to file', file))
  writeMd(ast, file)
}
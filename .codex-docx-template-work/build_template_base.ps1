param(
    [Parameter(Mandatory = $true)][string]$TemplateDocx,
    [Parameter(Mandatory = $true)][string]$SourceDocx,
    [Parameter(Mandatory = $true)][string]$OutputDocx
)

$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0

try {
    $targetDoc = $word.Documents.Open($TemplateDocx, $false, $false)
    $targetDoc.SaveAs2($OutputDocx, 16)

    $sourceDoc = $word.Documents.Open($SourceDocx, $false, $true)
    $sourceRange = $sourceDoc.Content.Duplicate
    if ($sourceRange.End -gt $sourceRange.Start) {
        $sourceRange.End = $sourceRange.End - 1
    }

    $targetRange = $targetDoc.Content.Duplicate
    if ($targetRange.End -gt $targetRange.Start) {
        $targetRange.End = $targetRange.End - 1
    }
    $targetRange.Delete()
    $insertRange = $targetDoc.Range(0, 0)
    $insertRange.FormattedText = $sourceRange.FormattedText

    $sourceDoc.Close($false)
    $targetDoc.Save()
    $targetDoc.Close($false)
} finally {
    $word.Quit()
}

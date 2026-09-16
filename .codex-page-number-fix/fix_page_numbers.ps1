param(
    [Parameter(Mandatory = $true)][string]$DocumentPath,
    [Parameter(Mandatory = $true)][string]$OutputPdf
)

$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0

try {
    $doc = $word.Documents.Open($DocumentPath, $false, $false)

    # Keep the cover unnumbered while making the next physical page page 1.
    # A zero-based section start plus a blank first-page footer achieves this
    # without introducing a layout-sensitive section break after the cover.
    $section = $doc.Sections.Item(1)
    $section.PageSetup.DifferentFirstPageHeaderFooter = -1
    $section.Headers.Item(2).Range.Text = ''
    $section.Footers.Item(2).Range.Text = ''
    $pageNumbers = $section.Footers.Item(1).PageNumbers
    $pageNumbers.RestartNumberingAtSection = $true
    $pageNumbers.StartingNumber = 0

    $doc.Repaginate()
    foreach ($field in $doc.Fields) {
        [void]$field.Update()
    }
    foreach ($contents in $doc.TablesOfContents) {
        $contents.Update()
        $contents.UpdatePageNumbers()
    }
    $doc.Repaginate()

    $doc.Save()
    $doc.ExportAsFixedFormat($OutputPdf, 17)

    Write-Output ("Pages=" + $doc.ComputeStatistics(2))
    Write-Output ("Sections=" + $doc.Sections.Count)
    Write-Output ("Equations=" + $doc.OMaths.Count)
    Write-Output ("TOCs=" + $doc.TablesOfContents.Count)
    Write-Output ("Shapes=" + $doc.Shapes.Count)
    Write-Output ("InlineShapes=" + $doc.InlineShapes.Count)

    $doc.Close($false)
} finally {
    $word.Quit()
}

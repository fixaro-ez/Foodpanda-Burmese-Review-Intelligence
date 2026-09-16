param(
    [Parameter(Mandatory = $true)][string]$InputDocx,
    [Parameter(Mandatory = $true)][string]$OutputDocx,
    [Parameter(Mandatory = $true)][string]$OutputPdf
)

$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0

try {
    $doc = $word.Documents.Open($InputDocx, $false, $false)

    foreach ($equation in $doc.OMaths) {
        $equation.Range.Font.Name = 'Cambria Math'
        $equation.Range.Font.Size = 12
    }

    $doc.Repaginate()
    foreach ($field in $doc.Fields) {
        [void]$field.Update()
    }
    foreach ($contents in $doc.TablesOfContents) {
        $contents.Update()
        $contents.UpdatePageNumbers()
    }
    $doc.Repaginate()

    $doc.SaveAs2($OutputDocx, 16)
    $doc.ExportAsFixedFormat($OutputPdf, 17)

    Write-Output ("Pages=" + $doc.ComputeStatistics(2))
    Write-Output ("Equations=" + $doc.OMaths.Count)
    Write-Output ("TOCs=" + $doc.TablesOfContents.Count)
    Write-Output ("InlineShapes=" + $doc.InlineShapes.Count)
    Write-Output ("Shapes=" + $doc.Shapes.Count)
    Write-Output ("Tables=" + $doc.Tables.Count)
    Write-Output ("Sections=" + $doc.Sections.Count)

    $doc.Close($false)
} finally {
    $word.Quit()
}

param(
    [Parameter(Mandatory = $true)][string]$InputDocx,
    [Parameter(Mandatory = $true)][string]$OutputDocx,
    [Parameter(Mandatory = $true)][string]$OutputPdf
)

$ErrorActionPreference = 'Stop'

function Find-Range {
    param($Document, [string]$Text)
    $range = $Document.Content.Duplicate
    $find = $range.Find
    $find.ClearFormatting()
    $find.Text = $Text
    $find.Forward = $true
    $find.Wrap = 0
    if (-not $find.Execute()) {
        throw "Marker not found: $Text"
    }
    return $range
}

function Replace-With-NativeEquation {
    param($Document, [string]$Marker, [string]$LinearText)
    $range = Find-Range -Document $Document -Text $Marker
    $range.Text = $LinearText
    $range.Font.Name = 'Cambria Math'
    $range.Font.Size = 11
    $mathRange = $Document.OMaths.Add($range)
    if ($mathRange.OMaths.Count -lt 1) {
        throw "Failed to create native equation for $Marker"
    }
    $mathRange.OMaths.Item(1).BuildUp()
}

$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0

try {
    $doc = $word.Documents.Open($InputDocx, $false, $false)

    # Replace the static placeholder with a native, updateable Word TOC.
    $tocMarker = Find-Range -Document $doc -Text '[[TOC]]'
    $tocStart = $tocMarker.Start
    $tocMarker.Text = ''
    $tocRange = $doc.Range($tocStart, $tocStart)
    $toc = $doc.TablesOfContents.Add(
        $tocRange,
        $true,
        1,
        3,
        $false,
        '',
        $true,
        $true,
        '',
        $true,
        $true,
        $true
    )
    $toc.TabLeader = 1

    foreach ($styleName in @('TOC 1', 'TOC 2', 'TOC 3')) {
        try {
            $style = $doc.Styles.Item($styleName)
            $style.Font.Name = 'Times New Roman'
            $style.Font.Size = 10.5
            $style.Font.Bold = 0
            $style.Font.Color = 0
            $style.ParagraphFormat.Alignment = 0
            $style.ParagraphFormat.SpaceBefore = 0
            $style.ParagraphFormat.SpaceAfter = 0
            $style.ParagraphFormat.LineSpacingRule = 0
        } catch {
            # A localized Word installation may not expose unused TOC styles.
        }
    }
    try { $doc.Styles.Item('TOC 1').Font.Bold = -1 } catch {}

    # Convert each linear expression into a real editable Word equation.
    Replace-With-NativeEquation $doc '[[EQ1]]' 'NS_a=(P_a-N_a)/(P_a+N_a+U_a)'
    Replace-With-NativeEquation $doc '[[EQ2]]' 'support(A→B)=n(A∩B)/N'
    Replace-With-NativeEquation $doc '[[EQ3]]' 'confidence(A→B)=n(A∩B)/n(A)'
    Replace-With-NativeEquation $doc '[[EQ4]]' 'lift(A→B)=confidence(A→B)/support(B)'
    Replace-With-NativeEquation $doc '[[EQ5]]' "x'=(x-min(x))/(max(x)-min(x))"
    Replace-With-NativeEquation $doc '[[EQ6]]' 'min_(μ_k) ∑_(x∈C_k) ‖x-μ_k‖^2'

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
    $doc.Close($false)
} finally {
    $word.Quit()
}

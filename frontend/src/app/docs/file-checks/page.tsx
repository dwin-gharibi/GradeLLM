import { GuidePage, guideMetadata } from "../guide-page";
import Link from "../guide-link";

export const metadata = guideMetadata("file-checks");

export default function Page() {
  return (
    <GuidePage slug="file-checks">
      <h2 id="receipt">Check what arrived</h2>
      <p>
        Suppose a learner submits <code>analysis.ipynb</code> and{" "}
        <code>report.pdf</code>. The feedback says the report lacks a
        conclusion. Check the saved files, the text available to the grader and
        the evidence behind that claim before deducting points.
      </p>
      <ol>
        <li>
          Open <Link href="/submissions">Submissions</Link> and filter by
          assignment. Select the learner’s row. In{" "}
          <strong>Submission details</strong>, match the attempt number,
          submission time and file count to the learner’s receipt.
        </li>
        <li>
          Choose <strong>Files</strong> and select each path. Open{" "}
          <strong>Details &amp; evidence</strong> or, before the first run,{" "}
          <strong>File details</strong>. Check <strong>Kind</strong>,{" "}
          <strong>Media type</strong> and <strong>Size</strong>. Compare the{" "}
          <strong>SHA-256 checksum</strong> with the original file’s checksum if
          you need to verify the exact copy.
        </li>
        <li>
          With a ZIP, check individual paths. The saved list can include the ZIP
          and its unpacked contents. GradeLLM skips paths such as{" "}
          <code>node_modules/</code> and <code>__pycache__/</code>. Oversized
          entries can also be skipped. Check{" "}
          <Link href="/docs/multipart#errors">upload limits</Link> if required
          files are missing.
        </li>
      </ol>
      <aside>
        <strong>Preview shows a limited view of UTF-8 text.</strong> Use{" "}
        <strong>Find in file</strong> and <strong>Wrap lines</strong> for code
        and notes. The view stops at 1,000 lines or 64 KiB. It requires{" "}
        <code>submission.read</code> and <code>run.override</code>. Anonymous
        grading and possible credential files block preview. A PDF can have
        extractable text even when this viewer cannot open it.
      </aside>

      <h2 id="inspect">Try extraction without grading</h2>
      <p>
        If you have a permitted copy of the original files and{" "}
        <code>rubric.read</code>, use <Link href="/judge">Judge anything</Link>{" "}
        to check how GradeLLM reads them. This uploads a separate copy for
        inspection. It creates no learner attempt and contacts no judge.
      </p>
      <ol>
        <li>
          Choose <strong>Attach files</strong>. The editor accepts up to eight
          nonempty files totaling 8 MiB. Choose <strong>Inspect files</strong>.
          You can leave the criterion blank.
        </li>
        <li>
          Expand <strong>Extracted text</strong> for each file. Check one
          distinctive sentence, a negative number and a unit against the
          original. The preview shows up to 4,000 characters of an excerpt
          capped at 60,000 bytes per file. Missing text beyond that preview
          needs a separate check.
        </li>
        <li>
          Read any warnings and expand <strong>Inspection findings</strong>{" "}
          where available. An unavailable check leaves a gap in the evidence. If
          you change the files, run inspection again. After a{" "}
          <Link href="/docs/inputs">quick judgment</Link>, check{" "}
          <strong>File evidence</strong> for the text size and findings included
          in that request.
        </li>
      </ol>

      <h2 id="documents">Find missing text in reports and scans</h2>
      <p>
        Quick inspection reads selectable PDF text and skips optical character
        recognition (OCR). For a saved grading run, open{" "}
        <strong>Grading history</strong> on the submission and select the run
        you’re investigating. Choose <strong>Evidence timeline</strong> and
        match the filename to the observations below.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">What you see</th>
            <th scope="col">What to check next</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">PDF with a scanned appendix</th>
            <td>
              Check <code>pdf.page_count</code> and any{" "}
              <code>pdf.page_extract_failed</code> entries. A selectable cover
              page can produce <code>pdf.has_text_layer</code> and cause{" "}
              <code>ocr.skipped</code> for the entire document. Verify the
              appendix separately before deciding the conclusion is missing.
            </td>
          </tr>
          <tr>
            <th scope="row">Scanned PDF or photo</th>
            <td>
              Look for <code>media.ocr</code> observations. If you see{" "}
              <code>ocr.unavailable</code>, check <strong>OCR</strong> in{" "}
              <Link href="/capabilities">Capabilities</Link>. The run needs an
              available provider that supports the document’s language and any
              handwriting requirement.
            </td>
          </tr>
          <tr>
            <th scope="row">Unreadable or uncertain recognition</th>
            <td>
              For <code>ocr.no_text</code> or <code>ocr.low_confidence</code>,
              compare names, signs and decimal points with the original. Request
              a searchable copy or transcript through the course’s approved
              process if the scan is unclear.
            </td>
          </tr>
          <tr>
            <th scope="row">Word document with a chart</th>
            <td>
              DOCX and ODT extraction reads paragraph text. Check that a table’s
              headings still match its values. For a chart, provide the image
              separately to an approved multimedia judge. Export legacy DOC
              files to DOCX or searchable PDF first.
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="notebooks">Read notebook history carefully</h2>
      <p>
        For a Jupyter notebook, inspect the code and Markdown cell sources.
        Embedded outputs are omitted from the text excerpt. The{" "}
        <code>notebook.analyze</code> worker examines saved counts and outputs
        without executing the cells.
      </p>
      <ul>
        <li>
          Compare <code>nb.cell_count</code> and <code>nb.code_cell_count</code>{" "}
          with the notebook you expected. For <code>nb.invalid_json</code>, ask
          for a fresh Jupyter export.
        </li>
        <li>
          Read the message beside <code>nb.execution_order_valid</code>. Saved
          counts of 1, 4 and 2 suggest that a later cell ran before an earlier
          one. Check which cell defines the data used in the conclusion.
        </li>
        <li>
          Investigate <code>nb.unexecuted_cells</code> and{" "}
          <code>nb.has_errors</code> together. Clearing all outputs can leave no
          recorded errors. If reproducibility earns points, verify it with an
          approved <Link href="/docs/sandboxes">isolated runner</Link>.
        </li>
      </ul>

      <h2 id="recover">Choose the right recovery</h2>
      <p>
        If a worker was unavailable, fix its configuration first. With grading
        permission, use <strong>Run actions</strong> and{" "}
        <strong>Requeue</strong> on the original run. Select{" "}
        <strong>Ignore the step cache</strong> when you need fresh measurements.
        Repeating metered work can incur charges. Compare both runs before{" "}
        <Link href="/docs/results">releasing a result</Link>.
      </p>
      <p>
        If a required file was missing from the hand-in, check the attempt
        policy with the instructor. A requeue uses the same files. When a
        revision is allowed, ask the learner to{" "}
        <Link href="/docs/learners#verify-attempt">
          submit the complete set
        </Link>{" "}
        and verify the new attempt number before grading.
      </p>
    </GuidePage>
  );
}

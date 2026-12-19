// The corpus view: the documents in the retrieval index, with the metadata
// retrieval filters and ranks by.

import { fetchDocuments } from '../../api/client';
import { useResource } from '../../hooks/useResource';
import { capitalize, formatCount, humanize } from '../../lib/format';
import { Badge } from '../common/Badge';
import { StateNotice } from '../common/StateNotice';
import './CorpusView.css';

const SUPERSEDED = 'superseded';

export function CorpusView() {
  const { resource: documents, reload } = useResource(fetchDocuments);

  return (
    <div className="corpus">
      <h2>Indexed documents</h2>
      <p className="corpus__intro muted">
        Retrieval searches these documents. A superseded revision stays searchable so that a
        conflict with the current revision can be reported, and it is ranked lower.
      </p>

      {documents.status === 'loading' && <StateNotice kind="loading" title="Loading documents" />}
      {documents.status === 'error' && (
        <StateNotice
          kind="error"
          title="The documents could not be listed"
          action={
            <button type="button" className="button" onClick={reload}>
              Try again
            </button>
          }
        >
          {documents.message}
        </StateNotice>
      )}
      {documents.status === 'ready' && documents.data.length === 0 && (
        <StateNotice kind="empty" title="The index holds no documents">
          Run the ingestion pipeline to index the corpus.
        </StateNotice>
      )}
      {documents.status === 'ready' && documents.data.length > 0 && (
        <table className="corpus__table">
          <caption className="visually-hidden">
            {formatCount(documents.data.length, 'indexed document revision')}
          </caption>
          <thead>
            <tr>
              <th scope="col">Document</th>
              <th scope="col">Type</th>
              <th scope="col">Revision</th>
              <th scope="col">Applies to</th>
              <th scope="col">Site and owner</th>
              <th scope="col">Index</th>
            </tr>
          </thead>
          <tbody>
            {documents.data.map((document) => (
              <tr key={document.source_file}>
                <th scope="row" data-label="Document">
                  <span className="mono">{document.doc_id}</span>
                  <span className="corpus__title">{document.title}</span>
                  <span className="mono muted">{document.source_file}</span>
                </th>
                <td data-label="Type">{capitalize(humanize(document.doc_type))}</td>
                <td data-label="Revision">
                  <span>
                    {document.revision}, effective {document.effective_date}
                  </span>
                  {document.status === SUPERSEDED ? (
                    <Badge tone="warning" icon="alert">
                      Superseded
                    </Badge>
                  ) : (
                    <Badge tone="neutral">{capitalize(document.status)}</Badge>
                  )}
                  {document.supersedes !== null && (
                    <span className="muted">Supersedes {document.supersedes}</span>
                  )}
                </td>
                <td data-label="Applies to">
                  <span>{document.asset_classes.join(', ') || 'any asset class'}</span>
                  <span className="mono muted">{document.applies_to.join(', ')}</span>
                </td>
                <td data-label="Site and owner">
                  <span>{document.site}</span>
                  <span className="muted">{document.owner}</span>
                </td>
                <td data-label="Index">
                  <span>{formatCount(document.chunk_count, 'chunk')}</span>
                  {document.quarantined_chunks > 0 && (
                    <Badge tone="danger" icon="shield">
                      {document.quarantined_chunks} withheld
                    </Badge>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

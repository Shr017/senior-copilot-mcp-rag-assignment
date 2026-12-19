// Everything known about why a step or an approved write failed.

import type { StepError } from '../../api/types';
import { JsonView } from './JsonView';
import './ErrorDetail.css';

interface ErrorDetailProps {
  error: StepError;
}

export function ErrorDetail({ error }: ErrorDetailProps) {
  return (
    <div className="error-detail">
      <p className="error-detail__message">
        <code className="error-detail__code">{error.code}</code> {error.message}
      </p>
      <dl className="fields">
        <dt>Retryable</dt>
        <dd>{error.retryable ? 'yes' : 'no'}</dd>
        <dt>Upstream status</dt>
        <dd>{error.upstream_status ?? 'none'}</dd>
      </dl>
      {error.details !== null && <JsonView value={error.details} label="Error details" />}
    </div>
  );
}

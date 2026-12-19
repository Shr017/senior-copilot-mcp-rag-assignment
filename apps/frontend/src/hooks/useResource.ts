// Loads one backend resource and exposes it with its loading and error state.

import { useCallback, useEffect, useState } from 'react';
import { describeError } from '../api/client';

export type Resource<T> =
  { status: 'loading' } | { status: 'ready'; data: T } | { status: 'error'; message: string };

export type Loader<T> = (signal: AbortSignal) => Promise<T>;

export interface ResourceHandle<T> {
  resource: Resource<T>;
  /** Load again with the original loader. */
  reload: () => void;
  /** Load again with another loader that returns the same resource. */
  loadWith: (loader: Loader<T>) => void;
}

/**
 * Load a resource when the component mounts.
 *
 * `load` must be a stable function, such as one exported by the API client.
 * A request still in flight is aborted when the component unmounts or a
 * new load starts, so a late answer never overwrites a newer one.
 */
export function useResource<T>(load: Loader<T>): ResourceHandle<T> {
  const [resource, setResource] = useState<Resource<T>>({ status: 'loading' });
  const [request, setRequest] = useState<{ load: Loader<T> }>({ load });

  useEffect(() => {
    const controller = new AbortController();
    request.load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) {
          setResource({ status: 'ready', data });
        }
      },
      (error: unknown) => {
        if (!controller.signal.aborted) {
          setResource({ status: 'error', message: describeError(error) });
        }
      },
    );
    return () => controller.abort();
  }, [request]);

  const loadWith = useCallback((loader: Loader<T>) => {
    setResource({ status: 'loading' });
    setRequest({ load: loader });
  }, []);
  const reload = useCallback(() => loadWith(load), [loadWith, load]);

  return { resource, reload, loadWith };
}

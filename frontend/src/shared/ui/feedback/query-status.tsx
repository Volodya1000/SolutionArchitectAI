import { Button } from '../button';

export function QueryStatus({
  query,
  failure,
  retryLabel,
  loading,
}: {
  query: { isError: boolean; fetchStatus: string; refetch: () => Promise<unknown> };
  failure: string;
  retryLabel: string;
  loading?: string;
}) {
  if (query.isError)
    return (
      <div role="alert" className="notice">
        {failure}{' '}
        <Button
          variant="ghost"
          onClick={() => {
            void query.refetch();
          }}
        >
          {retryLabel}
        </Button>
      </div>
    );
  return loading && query.fetchStatus === 'fetching' ? <p role="status">{loading}</p> : null;
}

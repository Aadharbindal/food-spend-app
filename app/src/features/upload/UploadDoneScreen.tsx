import { Redirect, router } from 'expo-router';
import { CircleCheck } from 'lucide-react-native';

import { LoadFailed } from '@/features/orders/LoadFailed';
import { needsNotice, type ShareNews } from '@/lib/shareNews';
import { useUploadQueue, type Batch } from '@/lib/uploadQueue';
import { Button } from '@/ui/primitives/Button';
import { Icon } from '@/ui/primitives/Icon';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { TextLink } from '@/ui/primitives/TextLink';
import { StateScreen } from '@/ui/StateScreen';
import { tokens } from '@/ui/tokens';

import { Added } from './Added';
import { BudgetWarning, useBudgetWarning } from './BudgetWarning';
import { useBatchResult, type BatchResult } from './batchResult';
import { NotAdded } from './NotAdded';
import { ShareNotice } from './ShareNotice';
import { nothingNew } from './uploadText';
import { useSummedUpNews } from './useShareNews';

const seeSpending = () => router.dismissTo('/');
const openFiles = () => router.replace('/upload');

/** Upload done (screen 8): what the batch added. Opened without one, it leads home. */
export function UploadDoneScreen() {
  const { lastBatch } = useUploadQueue();
  if (lastBatch === null) return <Redirect href="/" />;
  return <BatchSummary batch={lastBatch} />;
}

function BatchSummary({ batch }: { batch: Batch }) {
  const { data: result, error, isFetching, refetch } = useBatchResult(batch.done);
  const news = useSummedUpNews(result !== undefined);
  if (result === undefined) {
    if (error === null) return <Counting />;
    return (
      <LoadFailed
        title="Couldn’t load what was added"
        error={error}
        busy={isFetching}
        onRetry={() => void refetch()}
        other={{ label: 'See my spending', onPress: seeSpending }}
      />
    );
  }
  return <Summary batch={batch} result={result} news={news} />;
}

type SummaryProps = { batch: Batch; result: BatchResult; news: ShareNews | null };

function Summary({ batch, result, news }: SummaryProps) {
  const warning = useBudgetWarning(result.added);
  const celebrates = result.orders > 0;
  const someFailed = batch.failed.length > 0;
  const leftOut = (
    <>
      {warning && <BudgetWarning {...warning} />}
      <ShareNotice news={news} />
      {someFailed && <NotAdded items={batch.failed} short={celebrates} />}
    </>
  );
  const footer = (
    <>
      <Button kind="primary" label="See my spending" onPress={seeSpending} />
      {someFailed && <TextLink label="Go to those files" onPress={openFiles} />}
    </>
  );
  if (celebrates) {
    return (
      <Added
        result={result}
        footer={footer}
        crowded={warning !== null || someFailed || needsNotice(news)}
      >
        {leftOut}
      </Added>
    );
  }
  return (
    <StateScreen
      art={<Icon icon={CircleCheck} size="hero" color="muted" />}
      {...nothingNew(batch)}
      footer={footer}
    >
      {leftOut}
    </StateScreen>
  );
}

/** While the numbers are read: nothing is celebrated before it is known. */
function Counting() {
  return (
    <StateScreen
      art={<Skeleton {...tokens.size.dishCard} radius="xxl" />}
      title="Adding it up"
      body="Reading what your invoices added."
      footer={<Button kind="primary" label="See my spending" onPress={seeSpending} />}
    />
  );
}

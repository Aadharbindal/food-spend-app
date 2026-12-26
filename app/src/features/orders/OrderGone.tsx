import { ReceiptText } from 'lucide-react-native';

import { leave } from '@/lib/leave';
import { Button } from '@/ui/primitives/Button';
import { Icon } from '@/ui/primitives/Icon';
import { StateScreen } from '@/ui/StateScreen';

export function OrderGone() {
  return (
    <StateScreen
      art={<Icon icon={ReceiptText} size="hero" color="muted" />}
      title="This order is no longer here"
      body="It was deleted, maybe from another phone. Your other orders are fine."
      footer={<Button kind="primary" label="Back to orders" onPress={leave} />}
    />
  );
}

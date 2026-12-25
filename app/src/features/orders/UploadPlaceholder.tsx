import { FileUp } from 'lucide-react-native';

import { Button } from '@/ui/primitives/Button';
import { Icon } from '@/ui/primitives/Icon';
import { StateScreen } from '@/ui/StateScreen';

import { leave } from './leave';

/** Stands where the upload screen goes (M3 Task 10), so its button leads somewhere. */
export function UploadPlaceholder() {
  return (
    <StateScreen
      art={<Icon icon={FileUp} size="hero" color="muted" />}
      title="Uploading isn’t ready yet"
      body="This version of the app can’t add invoices. The next one will."
      footer={<Button kind="primary" label="Back to your orders" onPress={leave} />}
    />
  );
}

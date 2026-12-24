'use client';

import { useEffect, useState } from 'react';
import Card, { CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/Card';
import Button from '@/components/ui/Button';
import Input from '@/components/ui/Input';
import { KeyRound, Copy, Trash2 } from 'lucide-react';
import { useToast } from '@/lib/hooks/useToast';
import { apiKeysApi, type ApiKey } from '@/lib/api/apiKeys';

/**
 * Keys that let another application (Collecct) price solicitations in this organization.
 * A key is shown once, when it is made; afterwards only its first and last characters are.
 */
export default function ApiKeysCard() {
  const toast = useToast();
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [name, setName] = useState('');
  const [creating, setCreating] = useState(false);
  const [fresh, setFresh] = useState<string | null>(null);

  const load = () =>
    apiKeysApi
      .list()
      .then(setKeys)
      .catch(() => setKeys([]));

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, []);

  const create = async () => {
    setCreating(true);
    try {
      const made = await apiKeysApi.create(name.trim() || 'default');
      setFresh(made.key);
      setName('');
      await load();
    } catch (error: any) {
      toast.error(error.response?.data?.detail || "Couldn't create the key. Try again.");
    } finally {
      setCreating(false);
    }
  };

  const revoke = async (key: ApiKey) => {
    if (!window.confirm(`Revoke "${key.name}"? Anything connected with it stops working at once.`)) return;
    try {
      await apiKeysApi.revoke(key.id);
      await load();
      toast.success('Key revoked');
    } catch (error: any) {
      toast.error(error.response?.data?.detail || "Couldn't revoke the key. Try again.");
    }
  };

  const copy = async () => {
    if (!fresh) return;
    try {
      await navigator.clipboard.writeText(fresh);
      toast.success('Key copied');
    } catch {
      toast.error("Couldn't copy. Select the key and copy it by hand.");
    }
  };

  const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString() : 'never');

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="w-5 h-5" />
          API keys
        </CardTitle>
        <CardDescription>
          Connect Collecct to this organization so it can price solicitations here. A key can upload a
          solicitation and read its price. It cannot change settings, members or payment methods. Pricing
          started with a key is billed to this organization like any other proposal.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {fresh && (
          <div className="mb-4 p-4 rounded-lg border border-amber-300 bg-amber-50">
            <p className="text-sm font-medium mb-2">Copy this key now. It will not be shown again.</p>
            <div className="flex gap-2 items-center">
              <code className="flex-1 text-xs break-all p-2 rounded bg-background border">{fresh}</code>
              <Button variant="secondary" onClick={copy}>
                <Copy className="w-4 h-4 mr-2" />
                Copy
              </Button>
            </div>
            <button className="text-xs underline mt-2 text-muted-foreground" onClick={() => setFresh(null)}>
              I have saved it
            </button>
          </div>
        )}

        <div className="flex gap-2 items-end mb-4">
          <div className="flex-1">
            <Input
              label="Name for the new key"
              placeholder="default"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={80}
            />
          </div>
          <Button variant="primary" onClick={create} isLoading={creating}>
            Create key
          </Button>
        </div>

        {keys === null ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : keys.length === 0 ? (
          <p className="text-sm text-muted-foreground">No keys yet.</p>
        ) : (
          <ul className="divide-y rounded-lg border">
            {keys.map((k) => (
              <li key={k.id} className="flex items-center justify-between gap-3 p-3">
                <div className="min-w-0">
                  <div className="font-medium truncate">{k.name}</div>
                  <div className="text-xs text-muted-foreground">
                    <code>{k.hint}</code> · created {day(k.created_at)} · last used {day(k.last_used_at)}
                  </div>
                </div>
                <Button variant="danger" onClick={() => revoke(k)}>
                  <Trash2 className="w-4 h-4 mr-2" />
                  Revoke
                </Button>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

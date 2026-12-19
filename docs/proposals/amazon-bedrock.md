---
status: proposed
tracking: https://github.com/MODSetter/SurfSense/issues/2534
code:
  - surfsense_local/backend/modules/llm/providers/bedrock/
  - surfsense_local/backend/modules/llm/connections/
  - surfsense_local/backend/modules/agent/model_endpoint/
  - surfsense_local/frontend/src/features/models/remote/connections/
---

# Connect Amazon Bedrock text models

The desktop catalog lists Bedrock but users cannot select it. Let users add a
regional Runtime or Mantle connection for chat, Studio and agents through the
[existing form](../architecture/connections.md).

## Credentials and network access

Store a Bedrock API key in the encrypted connection field. For a keyless
Bedrock connection, explain that SurfSense signs requests with an access key
and secret already present in the environment or a shared credentials file.
Include the session token for temporary credentials. Keep IAM secrets out
of the form.

Resolve credentials offline. Reject profiles that require role assumption,
SSO, a credential process or metadata lookup. Explain how to export temporary
credentials before starting SurfSense. Never fall back to another identity.

Runtime uses separate regional hosts for inference and model discovery.
Ask for both in one prompt and retain a separate network setting for each.
Mantle uses one host. Follow the [network policy](../architecture/egress.md).

## Model selection

Allow an exact model ID with an optional API prefix. Both services offer
Chat Completions, Responses and Messages. Runtime also offers Converse and
InvokeModel. Preserve the model's tool and image capability checks. Leave
embeddings, speech and image generation out of scope.

## Acceptance criteria

- When network access is off, name each destination and wait for consent
  before sending anything.
- A profile with `role_arn` and `source_profile` fails locally even when
  Bedrock hosts are allowed. No STS request is made and the source profile
  is never used to sign a Bedrock request.
- With a key or temporary credentials, each route supports regular and
  streamed replies. A compatible model can receive an image and propose a
  tool call.
- Changing providers clears the old key. Deleting the last connection to a
  regional catalog removes its grant.

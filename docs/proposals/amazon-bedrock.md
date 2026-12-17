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
Bedrock connection, show that the app will sign requests using local AWS
environment or shared profile credentials, including temporary session tokens.
Keep IAM secrets out of the form. Resolve credentials offline.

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
- With a key or temporary credentials, each route supports regular and
  streamed replies. A compatible model can receive an image and propose a
  tool call.
- Changing providers clears the old key. Deleting the last connection to a
  regional catalog removes its grant.

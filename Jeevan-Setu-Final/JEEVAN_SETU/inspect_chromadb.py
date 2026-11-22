import chromadb

client = chromadb.PersistentClient(
    path="./vector_storage"
)

collection = client.get_collection(
    name="jeevan_setu_knowledge"
)

print("Collection:", collection.name)
print("Total stored chunks:", collection.count())

data = collection.get(
    include=["documents", "metadatas"]
)

for i, item_id in enumerate(data["ids"]):
    print("\n" + "=" * 60)
    print("ID:", item_id)

    print("DOCUMENT:")
    print(data["documents"][i])

    print("METADATA:")
    print(data["metadatas"][i])
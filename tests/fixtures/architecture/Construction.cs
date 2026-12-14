using System.Runtime.Serialization;
using System.Threading.Tasks;

namespace BeamNG.Cad.ConstructionFixture
{
    internal sealed class OrdinaryHelper { }

    [DataContract]
    public sealed class SavedSettings
    {
        [DataMember] public double Offset;
    }

    public sealed class OwnedEdit
#if EXPLICIT
        : System.IDisposable
#endif
    {
        private OwnedEdit() { }
        public static OwnedEdit Begin() { return new OwnedEdit(); }
        public int Count { get { return 1; } }
#if EXTRA
        public static OwnedEdit Unchecked() { return new OwnedEdit(); }
#elif OVERLOAD
        public static OwnedEdit Begin(bool skipReview) { return new OwnedEdit(); }
#elif INTERNAL
        internal static OwnedEdit Unchecked() { return new OwnedEdit(); }
#elif RAW
        internal static void OpenAssembly(string path) { }
#elif WRITE
        public void SaveUnchecked() { }
#elif SETTER
        public int Offset { get; internal set; }
#elif FIELD
        public int Offset;
#elif CONSTRUCTOR
        internal OwnedEdit(string path) { }
#elif PROPERTY
        public OwnedEdit Unchecked { get { return new OwnedEdit(); } }
#elif NESTED
        internal static class Factory
        {
            internal static OwnedEdit Unchecked() { return new OwnedEdit(); }
        }
#elif CACHED
        internal static readonly OwnedEdit Unchecked = new OwnedEdit();
#elif TASK
        internal static readonly Task<OwnedEdit> Unchecked = Task.FromResult(new OwnedEdit());
#elif HELPER
        public bool Changed { get; private set; }
        internal static class Helper
        {
            internal static void SaveUnchecked(OwnedEdit edit) { edit.Changed = true; }
        }
#elif REFERENCE
        private int offset;
        public ref int Offset { get { return ref offset; } }
#elif EXPLICIT
        public bool Changed { get; private set; }
        void System.IDisposable.Dispose() { Changed = true; }
#endif
        public void Commit() { }
    }

#if UNSAFE
    public sealed class OpenEdit
    {
        internal OpenEdit() { }
        public int Value { get; internal set; }
        public void Commit() { }
    }

    public static class NativeApi
    {
        public static Task<OpenEdit> BeginAsync() { return Task.FromResult(new OpenEdit()); }
    }
#endif
}
